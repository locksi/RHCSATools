"""Lab lifecycle: ownership, limits and state. The only code that calls a provider."""
import datetime as dt
import logging
from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import EnvironmentType, LabEnvironment, LabSnapshot, VirtualMachine
from .providers import get_provider
from .providers.base import DiskSpec, ProviderError, VMRef, VMSpec

logger = logging.getLogger(__name__)
Status = LabEnvironment.Status


@dataclass(frozen=True)
class MachineProfile:
    name: str
    vcpus: int
    memory_mib: int
    disk_sizes_gib: tuple[int, ...] = ()


@dataclass(frozen=True)
class LabProfile:
    key: str
    title: str
    description: str
    machines: tuple[MachineProfile, ...]


PROFILES = {p.key: p for p in (
    LabProfile("single", "Single server", "One server for files, users and services.",
               (MachineProfile("server", 2, 2048),)),
    LabProfile("storage", "Server with a spare disk", "One server with an empty 10 GiB virtual disk.",
               (MachineProfile("server", 2, 2048, (10,)),)),
)}

# Which actions make sense in which state.
ACTIONS = {
    "start": {Status.STOPPED},
    "stop": {Status.RUNNING, Status.PAUSED},
    "restart": {Status.RUNNING},
    "pause": {Status.RUNNING},
    "resume": {Status.PAUSED},
    "checkpoint": {Status.STOPPED},
    "restore": {Status.STOPPED},
    "reset": {Status.STOPPED, Status.RUNNING, Status.PAUSED, Status.ERROR},
    "destroy": {Status.CREATING, Status.STOPPED, Status.RUNNING, Status.PAUSED, Status.ERROR},
}
CHECKPOINT_NAME = "checkpoint"


class LabError(Exception):
    """A message that is safe to show the learner."""


def check_limits(profile: LabProfile):
    limits = settings.RHCSA_LAB_LIMITS
    if len(profile.machines) > limits["max_vms_per_lab"]:
        raise LabError("This lab needs more machines than the limit allows.")
    for machine in profile.machines:
        if (machine.vcpus > limits["max_vcpus_per_vm"]
                or machine.memory_mib > limits["max_memory_mib_per_vm"]
                or len(machine.disk_sizes_gib) > limits["max_extra_disks_per_vm"]
                or any(size > limits["max_disk_gib"] for size in machine.disk_sizes_gib)):
            raise LabError("This lab exceeds the configured resource limits.")


def current_lab(user):
    return LabEnvironment.objects.filter(owner=user).exclude(status=Status.DESTROYED).first()


def _ref(lab, machine):
    return VMRef(lab_id=str(lab.id), name=machine.name)


def _build_machines(lab, profile, provider):
    image = provider.list_base_images()[0]
    for item in profile.machines:
        disks = tuple(DiskSpec(f"disk{n}", size) for n, size in enumerate(item.disk_sizes_gib, 1))
        # Record the machine first so that a partial failure can still be cleaned up.
        machine = VirtualMachine.objects.create(
            lab=lab, name=item.name, image_id=image.id, vcpus=item.vcpus, memory_mib=item.memory_mib,
            disks=[{"name": d.name, "size_gib": d.size_gib} for d in disks], state="missing")
        info = provider.create_vm(VMSpec(
            ref=_ref(lab, machine), image_id=image.id, vcpus=item.vcpus,
            memory_mib=item.memory_mib, disks=disks))
        machine.state = info.state.value
        machine.save(update_fields=["state"])


def create_lab(user, profile_key):
    profile = PROFILES.get(profile_key)
    if profile is None:
        raise LabError("Unknown lab type.")
    check_limits(profile)
    provider = get_provider()
    readiness = provider.check_readiness()
    if not readiness.ready:
        raise LabError(readiness.summary)
    try:
        with transaction.atomic():
            lab = LabEnvironment.objects.create(
                owner=user, profile_key=profile.key, provider=provider.name,
                environment_type=EnvironmentType.SIMULATED if provider.is_simulated
                else EnvironmentType.LIBVIRT,
                expires_at=timezone.now() + dt.timedelta(
                    minutes=settings.RHCSA_LAB_LIMITS["lifetime_minutes"]))
    except IntegrityError:
        raise LabError("End the current lab before starting another.") from None
    try:
        _build_machines(lab, profile, provider)
    except ProviderError as exc:
        _record_error(lab, exc)
        raise LabError("The lab could not be created. This does not count against you.") from exc
    lab.status = Status.STOPPED
    lab.save(update_fields=["status"])
    return lab


def _record_error(lab, exc):
    logger.warning("Lab %s: %s", lab.id, exc)
    lab.status = Status.ERROR
    lab.last_error = str(exc)[:300]
    lab.save(update_fields=["status", "last_error"])


def perform(user, lab_id, action):
    """Run one lifecycle action on a lab the user owns.

    Raises LabEnvironment.DoesNotExist for someone else's lab.
    """
    if action not in ACTIONS:
        raise LabError("Unknown action.")
    failure = None
    with transaction.atomic():
        lab = LabEnvironment.objects.select_for_update().get(pk=lab_id, owner=user)
        if lab.status not in ACTIONS[action]:
            raise LabError(f"Cannot {action} a lab that is {lab.get_status_display().lower()}.")
        # A lab is only ever operated by the provider that created it.
        provider = get_provider(lab.provider)
        try:
            with transaction.atomic():
                _apply(lab, action, provider)
        except ProviderError as exc:
            failure = exc
    if failure:
        lab.refresh_from_db()
        _record_error(lab, failure)
        raise LabError("The lab operation failed. This does not count against you.") from failure
    return lab


def _apply(lab, action, provider):
    machines = list(lab.machines.all())
    if action == "destroy":
        for machine in machines:
            provider.destroy_vm(_ref(lab, machine))
        lab.status, lab.ended_at = Status.DESTROYED, timezone.now()
        lab.save(update_fields=["status", "ended_at"])
        return
    if action == "reset":
        for machine in machines:
            provider.destroy_vm(_ref(lab, machine))
        lab.machines.all().delete()
        _build_machines(lab, PROFILES[lab.profile_key], provider)
        lab.status, lab.last_error = Status.STOPPED, ""
        lab.save(update_fields=["status", "last_error"])
        return
    for machine in machines:
        ref = _ref(lab, machine)
        if action == "checkpoint":
            info = provider.create_checkpoint(ref, CHECKPOINT_NAME)
            LabSnapshot.objects.update_or_create(machine=machine, name=CHECKPOINT_NAME)
        elif action == "restore":
            info = provider.restore_checkpoint(ref, CHECKPOINT_NAME)
        elif action == "stop":
            info = provider.stop_vm(ref, force=True)
        else:
            info = getattr(provider, f"{action}_vm")(ref)
        machine.state = info.state.value
        machine.save(update_fields=["state"])
    lab.status = machines[0].state
    lab.save(update_fields=["status"])


def cleanup_expired(now=None):
    """Destroy abandoned labs. Returns (destroyed, failed)."""
    now = now or timezone.now()
    destroyed = failed = 0
    stale = LabEnvironment.objects.exclude(status=Status.DESTROYED).filter(expires_at__lt=now)
    for lab in stale.select_related("owner"):
        try:
            perform(lab.owner, lab.id, "destroy")
            destroyed += 1
        except LabError:
            failed += 1
    return destroyed, failed
