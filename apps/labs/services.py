"""Lab lifecycle: ownership, limits and state. Requests become background jobs (see jobs.py)."""
import datetime as dt
import logging
import secrets

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from . import jobs
from .models import EnvironmentType, LabEnvironment, LabJob, LabPolicy, VirtualMachine
from .providers import get_provider
from .providers.base import ProviderError
from .topology import TEMPLATES, Template

logger = logging.getLogger(__name__)
Status = LabEnvironment.Status
LIVE_VM_STATES = ("running", "paused")

# Which actions make sense in which state.
ACTIONS = {
    "start": {Status.STOPPED, Status.ERROR},
    "stop": {Status.RUNNING, Status.PAUSED, Status.ERROR},
    "restart": {Status.RUNNING},
    "pause": {Status.RUNNING},
    "resume": {Status.PAUSED},
    "checkpoint": {Status.STOPPED},
    "restore": {Status.STOPPED},
    "reset": {Status.STOPPED, Status.RUNNING, Status.PAUSED, Status.ERROR},
    "grade": {Status.RUNNING, Status.ERROR},
    "observe": {Status.RUNNING, Status.ERROR},
    "recover": {Status.RUNNING, Status.ERROR, Status.STOPPED},
    "destroy": {Status.CREATING, Status.STOPPED, Status.RUNNING, Status.PAUSED, Status.ERROR},
}
CHECKPOINT_NAME = "checkpoint"
FAILED_MESSAGE = "This does not count against you."


class LabError(Exception):
    """A message that is safe to show the learner."""


def allocated(exclude_lab=None):
    """Resources held by live labs, according to the application."""
    machines = VirtualMachine.objects.exclude(lab__status=Status.DESTROYED)
    if exclude_lab:
        machines = machines.exclude(lab=exclude_lab)
    totals = machines.aggregate(vcpus=Sum("vcpus"), memory=Sum("memory_mib"))
    return {"vms": machines.count(), "vcpus": totals["vcpus"] or 0, "memory_mib": totals["memory"] or 0,
            "storage_gib": sum(d["size_gib"] for m in machines for d in m.disks),
            "labs": LabEnvironment.objects.exclude(status=Status.DESTROYED).count()}


def requirements(template: Template, system_disk_gib: int = 10):
    """Estimated resources a template needs under the current profile."""
    limits = LabPolicy.load().limits
    count = len(template.machines)
    return {"vms": count, "vcpus": count * limits["vm_vcpus"], "memory_mib": count * limits["vm_memory_mib"],
            "storage_gib": sum(system_disk_gib + sum(m.extra_disks_gib) for m in template.machines)}


def check_limits(template: Template, image=None):
    """Refuse before anything is created. labd enforces its own ceilings as well."""
    hard, policy = settings.RHCSA_LAB_LIMITS, LabPolicy.load().limits
    if len(template.machines) > min(hard["max_vms_per_lab"], policy["max_vms"]):
        raise LabError("This lab needs more machines than your resource limits allow.")
    for machine in template.machines:
        if (policy["vm_vcpus"] > hard["max_vcpus_per_vm"]
                or policy["vm_memory_mib"] > hard["max_memory_mib_per_vm"]
                or len(machine.extra_disks_gib) > hard["max_extra_disks_per_vm"]
                or any(size > hard["max_disk_gib"] for size in machine.extra_disks_gib)):
            raise LabError("This lab exceeds the configured resource limits.")
    need = requirements(template, image.size_gib if image and image.size_gib else 10)
    used = allocated()
    if used["labs"] >= hard["max_active_labs_total"]:
        raise LabError("The maximum number of concurrent labs is already in use (resource limits).")
    for key, maximum, label in (
            ("vms", policy["max_vms"], "virtual machines"), ("vcpus", policy["max_vcpus"], "vCPUs"),
            ("memory_mib", policy["max_memory_mib"], "MiB of memory"),
            ("storage_gib", policy["max_storage_gib"], "GiB of storage")):
        if used[key] + need[key] > maximum:
            raise LabError(f"Resource limits: this would use {used[key] + need[key]} {label}; "
                           f"the profile allows {maximum}.")


def choose_image(provider):
    """The preferred image if usable, else the closest to the examination target."""
    usable = [i for i in provider.list_base_images() if i.validation != "checksum-mismatch"]
    if not usable:
        raise LabError("No base image is registered on the lab host. See the platform page.")
    preferred = LabPolicy.load().preferred_image
    rank = {"target": 0, "compatible-development": 1}
    usable.sort(key=lambda i: (i.id != preferred, rank.get(i.compatibility, 2), i.id))
    return usable[0]


def current_lab(user):
    return LabEnvironment.objects.filter(owner=user).exclude(status=Status.DESTROYED).first()


def _finish(job):
    """With inline jobs (development and tests) the outcome is known now; report failure."""
    if settings.RHCSA_JOBS_INLINE:
        job = jobs.run_inline(job)
        if job.status != LabJob.Status.SUCCEEDED:
            raise LabError(f"The lab operation failed: {job.error or job.get_status_display()} {FAILED_MESSAGE}")
    return job


def create_lab(user, template_key, *, start=False, setup=None, image=None, probe=None):
    template = TEMPLATES.get(template_key)
    if template is None or not template.enabled:
        raise LabError("Unknown lab type.")
    provider = get_provider()
    readiness = provider.check_readiness()
    if not readiness.ready:
        raise LabError(readiness.summary)
    try:
        image = image or choose_image(provider)
    except ProviderError as exc:
        raise LabError(str(exc)) from exc
    check_limits(template, image)
    policy = LabPolicy.load()
    try:
        with transaction.atomic():
            lab = LabEnvironment.objects.create(
                owner=user, profile_key=template.key, provider=provider.name, setup=setup or {}, probe=probe or {},
                host=settings.RHCSA_DEFAULT_HOST,
                environment_type=EnvironmentType.SIMULATED if provider.is_simulated
                else EnvironmentType.LIBVIRT,
                image_id=image.id, distro=image.distro, distro_version=image.version,
                emulated=not provider.is_simulated and readiness.virtualization == "emulated",
                login_password="" if provider.is_simulated else secrets.token_hex(6),
                expires_at=timezone.now() + dt.timedelta(minutes=min(
                    policy.limits["lifetime_minutes"], settings.RHCSA_LAB_LIMITS["lifetime_minutes_max"])))
            job = jobs.enqueue(lab, "create", {"start": start})
    except IntegrityError:
        raise LabError("End the current lab before starting another.") from None
    _finish(job)
    lab.refresh_from_db()
    return lab


def perform(user, lab_id, action, params=None):
    """Request one lifecycle action on a lab the user owns.

    Raises LabEnvironment.DoesNotExist for someone else's lab.
    """
    if action not in ACTIONS:
        raise LabError("Unknown action.")
    try:
        with transaction.atomic():
            lab = LabEnvironment.objects.select_for_update().get(pk=lab_id, owner=user)
            if lab.jobs.filter(status__in=LabJob.ACTIVE).exists():
                raise LabError("An operation is already running on this lab.")
            if lab.status not in ACTIONS[action]:
                raise LabError(f"Cannot {action} a lab that is {lab.get_status_display().lower()}.")
            if action == "restore" and lab.machines.filter(snapshots__isnull=True).exists():
                raise LabError("There is no checkpoint to restore.")
            lab.last_activity_at = timezone.now()
            lab.save(update_fields=["last_activity_at"])
            job = jobs.enqueue(lab, action, params)
    except IntegrityError:
        raise LabError("An operation is already running on this lab.") from None
    _finish(job)
    lab.refresh_from_db()
    return lab


def cancel(user, job_id):
    job = LabJob.objects.get(pk=job_id, owner=user)
    if not jobs.request_cancel(job):
        raise LabError("That operation has already finished.")


def retry(user, job_id):
    """Run a failed operation again as a new job."""
    job = LabJob.objects.select_related("lab").get(pk=job_id, owner=user)
    if job.is_active or job.status == LabJob.Status.SUCCEEDED:
        raise LabError("Only a failed or cancelled operation can be retried.")
    if job.lab.status == Status.DESTROYED:
        raise LabError("That lab has ended. Start a new one.")
    # Retrying a failed build means rebuilding from the clean image.
    operation = "reset" if job.operation in {"create", "reset"} else job.operation
    return perform(user, job.lab_id, operation)


def _request_system(lab, action):
    """Queue an action on the system's behalf (expiry, idleness). Returns False if it could not."""
    try:
        perform(lab.owner, lab.id, action)
    except LabError:
        return False
    return True


def cleanup_expired(now=None):
    """Destroy abandoned labs. Returns (destroyed or queued, failed)."""
    now = now or timezone.now()
    done = failed = 0
    stale = LabEnvironment.objects.exclude(status=Status.DESTROYED).filter(expires_at__lt=now)
    for lab in stale.select_related("owner"):
        for job in lab.jobs.filter(status=LabJob.Status.QUEUED):
            jobs.request_cancel(job)
        lab.refresh_from_db()
        if lab.status == Status.DESTROYED or _request_system(lab, "destroy"):
            done += 1
        else:
            failed += 1
    return done, failed


def stop_idle(now=None):
    """Power off running labs nobody has touched. Disks are kept."""
    now = now or timezone.now()
    limit = now - dt.timedelta(minutes=LabPolicy.load().limits["idle_minutes"])
    idle = LabEnvironment.objects.filter(status__in=LIVE_VM_STATES, last_activity_at__lt=limit)
    # Thinking about an exam task is not abandonment: a running exam is never powered off for being quiet.
    idle = idle.exclude(attempts__exam__deadline__gt=now)
    return sum(_request_system(lab, "stop") for lab in idle.select_related("owner"))


def remove_orphans():
    """Destroy lab resources on the host that no live lab owns. Returns the count removed."""
    provider = get_provider()
    removed = 0
    try:
        present = provider.list_labs()
        # Read the database after the host: a lab is always recorded before it is built.
        live = {str(pk) for pk in LabEnvironment.objects.exclude(status=Status.DESTROYED)
                .values_list("pk", flat=True)}
        for lab_id in set(present) - live:
            provider.destroy_lab(lab_id)
            logger.info("Removed orphaned resources of lab %s", lab_id)
            removed += 1
    except ProviderError as exc:
        raise LabError(f"Could not clean up the lab host: {exc}") from exc
    return removed
