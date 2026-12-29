import json

from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from . import readiness, services
from .models import HostReadinessReport, LabEnvironment
from .providers import get_provider

MAX_REPORT_BYTES = 200_000
ACTION_MESSAGES = {
    "start": "Lab started.", "stop": "Lab powered off.", "restart": "Lab restarted.",
    "pause": "Lab paused.", "resume": "Lab resumed.", "checkpoint": "Checkpoint saved.",
    "restore": "Checkpoint restored.", "reset": "Fresh lab ready.", "destroy": "Lab ended.",
}


@require_GET
def home(request):
    provider = get_provider()
    lab = services.current_lab(request.user)
    allowed = {name for name, states in services.ACTIONS.items() if lab and lab.status in states}
    has_checkpoint = bool(lab) and lab.machines.filter(snapshots__isnull=False).exists()
    if not has_checkpoint:
        allowed.discard("restore")
    return render(request, "labs/home.html", {
        "active": "lab", "lab": lab, "allowed": allowed,
        "profile": services.PROFILES.get(lab.profile_key) if lab else None,
        "profiles": services.PROFILES.values(), "readiness": provider.check_readiness(),
        "history": LabEnvironment.objects.filter(owner=request.user, status="destroyed")[:5],
        "limits": settings.RHCSA_LAB_LIMITS,
    })


@require_POST
def create(request):
    try:
        services.create_lab(request.user, request.POST.get("profile", ""))
        messages.success(request, "Lab created.")
    except services.LabError as exc:
        messages.error(request, str(exc))
    return redirect("labs:home")


@require_POST
def action(request, lab_id, name):
    try:
        services.perform(request.user, lab_id, name)
    except LabEnvironment.DoesNotExist:
        raise Http404 from None
    except services.LabError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, ACTION_MESSAGES[name])
    return redirect("labs:home")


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
