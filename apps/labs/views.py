import json

from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.exercises.services import open_attempt

from . import readiness, services
from .models import HostReadinessReport, LabEnvironment, LabJob, LabPolicy, VirtualMachine
from .profiles import PROFILES
from .providers import get_provider
from .providers.base import ProviderError
from .topology import TEMPLATES

MAX_REPORT_BYTES = 200_000
ACTION_MESSAGES = {
    "start": "Lab started.", "stop": "Lab powered off.", "restart": "Lab restarted.",
    "pause": "Lab paused.", "resume": "Lab resumed.", "checkpoint": "Checkpoint saved.",
    "restore": "Checkpoint restored.", "reset": "Fresh lab ready.", "destroy": "Lab ended.",
}
QUEUED_MESSAGE = "Request queued. Progress is shown below."


def _lab_context(request):
    lab = services.current_lab(request.user)
    job = lab.jobs.first() if lab else None
    machines = list(lab.machines.prefetch_related("snapshots")) if lab else []
    allowed = set()
    if lab and not (job and job.is_active):
        allowed = {name for name, states in services.ACTIONS.items() if lab.status in states}
        if not machines or any(not m.snapshots.all() for m in machines):
            allowed.discard("restore")
        if lab.status == "error":
            if not machines or any(m.state == "missing" for m in machines):
                allowed -= {"start", "stop"}
    return {
        "lab": lab, "job": job, "machines": machines, "allowed": allowed,
        "template": TEMPLATES.get(lab.profile_key) if lab else None,
        "console_names": [f"rhl-{lab.id.hex}-{m.name}" for m in machines] if lab else [],
        "worker_needed": bool(job and job.is_active and not settings.RHCSA_JOBS_INLINE),
        "exercise": open_attempt(request.user) if lab else None,
    }


def _provider_status():
    provider = get_provider()
    return provider, provider.check_readiness()


@require_GET
def home(request):
    _, status = _provider_status()
    return render(request, "labs/home.html", {
        "active": "lab", "readiness": status,
        "templates": [t for t in TEMPLATES.values() if t.enabled],
        "history": LabEnvironment.objects.filter(owner=request.user, status="destroyed")[:5],
        "operations": LabJob.objects.filter(owner=request.user).select_related("lab")[:8],
        "policy": LabPolicy.load(), **_lab_context(request),
    })


@require_GET
def status(request):
    """The current lab card, polled while a job is running."""
    context = _lab_context(request)
    response = render(request, "labs/_lab.html", context)
    if not (context["job"] and context["job"].is_active):
        response["HX-Refresh"] = "true"  # finished: reload so every part of the page agrees
    return response


@require_GET
def platform(request):
    provider, state = _provider_status()
    images, capacity, problem = [], None, ""
    if state.ready or state.items:
        try:
            images, capacity = provider.list_base_images(), provider.host_capacity()
        except ProviderError as exc:
            problem = str(exc)
    policy = LabPolicy.load()
    used = services.allocated()
    usage = [("Virtual machines", used["vms"], policy.limits["max_vms"], ""),
             ("vCPUs", used["vcpus"], policy.limits["max_vcpus"], ""),
             ("Memory", used["memory_mib"], policy.limits["max_memory_mib"], "MiB"),
             ("Storage", used["storage_gib"], policy.limits["max_storage_gib"], "GiB")]
    return render(request, "labs/platform.html", {
        "active": "lab", "readiness": state, "simulated": provider.is_simulated, "problem": problem,
        "images": images, "capacity": capacity, "usage": usage, "policy": policy, "profiles": PROFILES,
        "templates": [(t, services.requirements(t)) for t in TEMPLATES.values()],
        "machines": VirtualMachine.objects.exclude(lab__status="destroyed").select_related("lab"),
    })


@require_POST
def policy(request):
    current = LabPolicy.load()
    profile = request.POST.get("profile", "")
    image = request.POST.get("image", "")[:60]
    if profile not in PROFILES:
        messages.error(request, "Unknown resource profile.")
    else:
        current.profile, current.preferred_image = profile, image
        current.save()
        messages.success(request, "Resource settings saved. They apply to new labs.")
    return redirect("labs:platform")


@require_POST
def cleanup(request):
    try:
        removed = services.remove_orphans()
        expired, failed = services.cleanup_expired()
    except services.LabError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Cleanup: {removed} orphaned and {expired} expired lab(s) removed"
                                  f"{f', {failed} could not be' if failed else ''}.")
    return redirect("labs:platform")


@require_POST
def create(request):
    try:
        services.create_lab(request.user, request.POST.get("profile", ""), start=bool(request.POST.get("start")))
        messages.success(request, "Lab ready." if settings.RHCSA_JOBS_INLINE else QUEUED_MESSAGE)
    except services.LabError as exc:
        messages.error(request, str(exc))
    return redirect("labs:home")


def _respond(request, call, success):
    try:
        call()
    except (LabEnvironment.DoesNotExist, LabJob.DoesNotExist):
        raise Http404 from None
    except services.LabError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, success)
    return redirect("labs:home")


@require_POST
def action(request, lab_id, name):
    message = ACTION_MESSAGES.get(name, "Done.") if settings.RHCSA_JOBS_INLINE else QUEUED_MESSAGE
    return _respond(request, lambda: services.perform(request.user, lab_id, name), message)


@require_POST
def cancel_job(request, job_id):
    return _respond(request, lambda: services.cancel(request.user, job_id), "Cancellation requested.")


@require_POST
def retry_job(request, job_id):
    return _respond(request, lambda: services.retry(request.user, job_id),
                    "Retried." if settings.RHCSA_JOBS_INLINE else QUEUED_MESSAGE)


@require_GET
def host(request):
    latest = HostReadinessReport.objects.first()
    return render(request, "labs/host.html", {
        "active": "lab", "latest": latest,
        "groups": readiness.group_results(latest.report) if latest else [],
    })


@require_POST
def host_check(request):
    report = readiness.run_checks()
    HostReadinessReport.objects.create(
        source=HostReadinessReport.Source.LOCAL, verdict=report["verdict"], report=report)
    messages.success(request, "Checked the machine that runs this web application.")
    return redirect("labs:host")


@require_POST
def host_upload(request):
    upload = request.FILES.get("report")
    try:
        if upload is None:
            raise ValueError("Choose a report file.")
        if upload.size > MAX_REPORT_BYTES:
            raise ValueError("That file is too large to be a readiness report.")
        report = readiness.parse_report(json.loads(upload.read().decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        messages.error(request, "That file is not a JSON readiness report.")
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        HostReadinessReport.objects.create(
            source=HostReadinessReport.Source.UPLOADED, verdict=report["verdict"], report=report)
        messages.success(request, "Report imported.")
    return redirect("labs:host")
