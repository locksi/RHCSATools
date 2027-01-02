"""A small database-backed job queue for slow virtualization work.

Every provider operation is safe to repeat, so a job interrupted by a crash is
simply run again. One job per lab is active at a time (database constraint).
"""
import datetime as dt
import logging
import threading
import time

from django.conf import settings
from django.db import connection
from django.utils import timezone

from .models import LabEnvironment, LabJob, LabPolicy, LabSnapshot, VirtualMachine
from .providers import get_provider
from .providers.base import (
    DiskSpec,
    InterfaceSpec,
    ProviderError,
    ProviderRejected,
    VMRef,
    VMSpec,
    VMState,
)
from .topology import TEMPLATES

logger = logging.getLogger(__name__)
Status = LabEnvironment.Status
Job = LabJob.Status

TIMEOUTS = {"create": 900, "reset": 900, "start": 420, "restart": 420, "stop": 240,
            "checkpoint": 600, "restore": 600, "destroy": 300, "grade": 1800, "recover": 900, "observe": 150}
BUILDS = {"create", "reset"}
#: Operations other applications add: name -> (run, on failure). They never mark the lab as broken.
HANDLERS: dict = {}


def register(operation, run, failed):
    HANDLERS[operation] = (run, failed)


class Cancelled(Exception):
    pass


class TimedOut(Exception):
    pass


def enqueue(lab, operation, params=None):
    return LabJob.objects.create(
        lab=lab, owner_id=lab.owner_id, operation=operation, params=params or {},
        timeout_seconds=TIMEOUTS.get(operation, 120), progress="Waiting for the worker")


def request_cancel(job) -> bool:
    """Queued jobs stop at once; a running job stops at its next step."""
    if LabJob.objects.filter(pk=job.pk, status=Job.QUEUED).update(
            status=Job.CANCELLED, finished_at=timezone.now(), progress=""):
        job.refresh_from_db()
        if job.operation == "create":  # a queued reset has not touched the existing lab
            _abandon_build(job)
        if job.operation in HANDLERS:  # it will never run, so whoever queued it must hear now
            HANDLERS[job.operation][1](job, "Cancelled.")
        return True
    return bool(LabJob.objects.filter(pk=job.pk, status=Job.RUNNING).update(cancel_requested=True))


def claim(worker: str, job_id=None):
    """Take one queued job. The conditional update makes this safe with several workers."""
    queued = LabJob.objects.filter(status=Job.QUEUED, run_after__lte=timezone.now()).order_by("created_at")
    if job_id:
        queued = queued.filter(pk=job_id)
    for pk in queued.values_list("pk", flat=True)[:5]:
        now = timezone.now()
        if LabJob.objects.filter(pk=pk, status=Job.QUEUED).update(
                status=Job.RUNNING, worker=worker, started_at=now, heartbeat_at=now):
            job = LabJob.objects.select_related("lab").get(pk=pk)
            job.attempts += 1
            job.save(update_fields=["attempts"])
            return job
    return None


class Context:
    """What a running job may use: progress reports and the cancel and deadline checks."""

    def __init__(self, job):
        self.job = job
        self.deadline = time.monotonic() + job.timeout_seconds

    def step(self, message):
        LabJob.objects.filter(pk=self.job.pk).update(progress=message, heartbeat_at=timezone.now())
        self.check()

    def check(self):
        if LabJob.objects.filter(pk=self.job.pk, cancel_requested=True).exists():
            raise Cancelled
        if time.monotonic() > self.deadline:
            raise TimedOut


def _heartbeat(job_id, stop):
    while not stop.wait(settings.RHCSA_JOB_HEARTBEAT_SECONDS):
        LabJob.objects.filter(pk=job_id, status=Job.RUNNING).update(heartbeat_at=timezone.now())
    connection.close()


def execute(job):
    """Run a claimed job to a terminal state, or back to queued for a retry."""
    stop = threading.Event()
    if settings.RHCSA_JOB_HEARTBEAT_SECONDS:
        threading.Thread(target=_heartbeat, args=(job.pk, stop), daemon=True).start()
    # A reset that has not started discarding machines must leave them alone if it is cancelled.
    job.mutated = job.operation == "create"
    try:
        lab = job.lab
        provider = get_provider(lab.provider, lab.host)
        _apply(lab, job, provider, Context(job))
    except Cancelled:
        _fail(job, Job.CANCELLED, "Cancelled.")
    except TimedOut:
        _fail(job, Job.TIMED_OUT, "The operation took longer than its time limit.")
    except ProviderRejected as exc:
        # A refusal (limits, missing checkpoint) leaves an existing lab usable.
        _fail(job, Job.FAILED, str(exc), keep_lab=job.operation not in BUILDS | {"start", "restart"})
    except ProviderError as exc:
        if job.attempts < job.max_attempts:
            _requeue(job, str(exc))
        else:
            _fail(job, Job.FAILED, str(exc))
    except Exception:
        logger.exception("Job %s crashed", job.pk)
        _fail(job, Job.FAILED, "Internal error; see the worker log.")
    else:
        LabJob.objects.filter(pk=job.pk).update(
            status=Job.SUCCEEDED, finished_at=timezone.now(), progress="", error="")
    finally:
        stop.set()
    job.refresh_from_db()
    return job


def _requeue(job, error):
    delay = 0 if settings.RHCSA_JOBS_INLINE else 5 * 3 ** (job.attempts - 1)
    logger.warning("Job %s attempt %s failed, will retry: %s", job.pk, job.attempts, error)
    LabJob.objects.filter(pk=job.pk).update(
        status=Job.QUEUED, error=error[:300], progress="Retrying shortly", worker="",
        run_after=timezone.now() + dt.timedelta(seconds=delay))


def _abandon_build(job) -> bool:
    """After a failed or cancelled build, leave nothing behind on the host."""
    lab = job.lab
    try:
        get_provider(lab.provider, lab.host).destroy_lab(str(lab.id))
    except ProviderError as exc:
        logger.warning("Lab %s: cleanup after failure also failed: %s", lab.id, exc)
        return False  # the orphan sweep or "End lab" removes it later
    lab.machines.update(state=VMState.MISSING.value)
    if job.status == Job.CANCELLED and job.operation == "create":
        LabEnvironment.objects.filter(pk=lab.pk).update(status=Status.DESTROYED, ended_at=timezone.now())
    return True


def _fail(job, status, message, *, keep_lab=False):
    logger.warning("Job %s %s: %s", job.pk, status, message)
    LabJob.objects.filter(pk=job.pk).update(
        status=status, finished_at=timezone.now(), progress="", error=message[:300])
    job.refresh_from_db()
    if job.operation in HANDLERS:
        HANDLERS[job.operation][1](job, message)
        return
    built = job.operation in BUILDS and getattr(job, "mutated", True)
    lab = LabEnvironment.objects.filter(pk=job.lab_id).exclude(status=Status.DESTROYED)
    if keep_lab or (status == Job.CANCELLED and not built):
        lab.update(last_error="" if status == Job.CANCELLED else message[:300])
        return
    lab.update(status=Status.ERROR, last_error=message[:300])
    if built:
        _abandon_build(job)


def _ref(lab, machine):
    return VMRef(lab_id=str(lab.id), name=machine.name)


def _set_status(lab, status, **extra):
    lab.status = status
    lab.last_error = ""
    for key, value in extra.items():
        setattr(lab, key, value)
    lab.save(update_fields=["status", "last_error", *extra])


def _record_state(machine, info):
    machine.state = info.state.value
    machine.save(update_fields=["state"])


def _wait_for_boot(provider, lab, machines, context):
    deadline = min(context.deadline, time.monotonic() + settings.RHCSA_BOOT_TIMEOUT_SECONDS)
    for machine in machines:
        context.step(f"Waiting for {machine.name} to reach a login prompt")
        while not provider.boot_ready(_ref(lab, machine)):
            if time.monotonic() > deadline:
                raise ProviderRejected(f"{machine.name} did not reach a login prompt in time.")
            time.sleep(settings.RHCSA_BOOT_POLL_SECONDS)
            context.check()


def _setup_for(lab, name, first):
    """The first machine gets the exercise's starting state; others only what the exercise names them."""
    if not first:
        return lab.setup.get("others", {}).get(name, {})
    return {key: value for key, value in lab.setup.items() if key != "others"}


def _build(lab, provider, context):
    template = TEMPLATES[lab.profile_key]
    limits = LabPolicy.load().limits
    lab.generation += 1
    lab.baseline = {}
    lab.save(update_fields=["generation", "baseline"])
    context.step("Removing anything left from an earlier attempt")
    provider.destroy_lab(str(lab.id))
    lab.machines.all().delete()
    context.step("Creating the isolated lab network")
    provider.create_network(str(lab.id))
    names = tuple(m.name for m in template.machines)
    for number, item in enumerate(template.machines, 1):
        context.step(f"Creating {item.name} ({number} of {len(template.machines)})")
        disks = tuple(DiskSpec(f"disk{n}", size) for n, size in enumerate(item.extra_disks_gib, 1))
        # Record the machine first so that a partial failure can still be cleaned up.
        machine = VirtualMachine.objects.create(
            lab=lab, name=item.name, image_id=lab.image_id, vcpus=limits["vm_vcpus"],
            memory_mib=limits["vm_memory_mib"], disks=[{"name": d.name, "size_gib": d.size_gib} for d in disks],
            state=VMState.MISSING.value)
        info = provider.create_vm(VMSpec(
            ref=_ref(lab, machine), image_id=lab.image_id, vcpus=machine.vcpus,
            memory_mib=machine.memory_mib, disks=disks, peers=names, login_password=lab.login_password,
            interfaces=tuple(InterfaceSpec(f"nic{n}") for n in range(item.interfaces)),
            setup=_setup_for(lab, item.name, number == 1)))
        machine.state = info.state.value
        machine.address = info.interfaces[0].address if info.interfaces else ""
        machine.save(update_fields=["state", "address"])


def _start(lab, provider, context):
    machines = list(lab.machines.all())
    for machine in machines:
        context.step(f"Starting {machine.name}")
        ref = _ref(lab, machine)
        info = provider.inspect_vm(ref)
        if info.state != VMState.RUNNING:
            info = provider.start_vm(ref)
        _record_state(machine, info)
    _wait_for_boot(provider, lab, machines, context)
    if lab.setup:
        others = lab.setup.get("others", {})
        for machine in machines[1:]:
            if machine.name in others:
                _wait_for_setup(provider, lab, machine, context, record=False)
        # The graded machine last: its baseline is taken once everything it depends on is ready.
        _wait_for_setup(provider, lab, machines[0], context)


def _wait_for_setup(provider, lab, machine, context, record=True):
    """An exercise is offered only once the guest confirms its starting state exists."""
    deadline = min(context.deadline, time.monotonic() + settings.RHCSA_BOOT_TIMEOUT_SECONDS)
    context.step("Preparing the exercise inside the machine")
    while True:
        state, detail = provider.setup_status(_ref(lab, machine))
        if state == "ok":
            if record:
                _record_baseline(provider, lab, machine)
            return
        if state == "missing":
            raise ProviderRejected(f"This base image cannot run the exercise: the command '{detail}' is "
                                   "not installed. Register a prepared image (see the base image guide).")
        if state == "failed":
            raise ProviderRejected(f"The exercise could not be prepared ({detail or 'unknown step'}).")
        if time.monotonic() > deadline:
            raise ProviderRejected("The exercise was not ready in time.")
        time.sleep(settings.RHCSA_BOOT_POLL_SECONDS)
        context.check()


def _record_baseline(provider, lab, machine):
    """The starting state, so grading can tell what was preserved. Kept from the first boot only."""
    if not lab.probe or lab.baseline:
        return
    try:
        lab.baseline = provider.collect_facts(_ref(lab, machine), lab.probe)
    except ProviderError as exc:  # the exercise still works; preservation becomes unverifiable
        logger.warning("Lab %s: the starting state could not be recorded: %s", lab.id, exc)
        return
    lab.save(update_fields=["baseline"])


def _apply(lab, job, provider, context):
    action = job.operation
    if action in HANDLERS:
        HANDLERS[action][0](lab, job, provider, context)
        return
    if action == "destroy":
        context.step("Removing machines, disks and network")
        provider.destroy_lab(str(lab.id))
        lab.machines.update(state=VMState.MISSING.value)
        _set_status(lab, Status.DESTROYED, ended_at=timezone.now())
        return
    if action in BUILDS:
        job.mutated = True
        _build(lab, provider, context)
        if job.params.get("start"):
            _set_status(lab, Status.STOPPED)
            _start(lab, provider, context)
            _set_status(lab, Status.RUNNING)
        else:
            _set_status(lab, Status.STOPPED)
        return
    if action == "start":
        _start(lab, provider, context)
        _set_status(lab, Status.RUNNING)
        return
    machines = list(lab.machines.all())
    for machine in machines:
        ref = _ref(lab, machine)
        context.step(f"{action.capitalize()}: {machine.name}")
        current = provider.inspect_vm(ref).state
        if action == "stop":
            info = provider.inspect_vm(ref) if current == VMState.STOPPED else provider.stop_vm(
                ref, force=current == VMState.PAUSED)
        elif action == "pause":
            info = provider.inspect_vm(ref) if current == VMState.PAUSED else provider.pause_vm(ref)
        elif action == "resume":
            info = provider.inspect_vm(ref) if current == VMState.RUNNING else provider.resume_vm(ref)
        elif action == "restart":
            info = provider.restart_vm(ref)
        elif action == "checkpoint":
            info = provider.create_checkpoint(ref, "checkpoint")
            LabSnapshot.objects.update_or_create(machine=machine, name="checkpoint")
        elif action == "restore":
            info = provider.restore_checkpoint(ref, "checkpoint")
            lab.generation += 1
            lab.save(update_fields=["generation"])
        else:
            raise ProviderRejected("Unknown operation.")
        _record_state(machine, info)
    if action == "restart":
        time.sleep(settings.RHCSA_BOOT_POLL_SECONDS)  # let the old login prompt go away
        _wait_for_boot(provider, lab, machines, context)
    _set_status(lab, machines[0].state)


def run_inline(job):
    """Run a job now, retries included. For development and tests."""
    while True:
        claimed = claim("inline", job.pk)
        if claimed is None:
            break
        job = execute(claimed)
        if job.status != Job.QUEUED:
            break
    job.refresh_from_db()
    return job


def recover_stale(now=None):
    """Jobs whose worker died: run them again, or give up and clean up."""
    now = now or timezone.now()
    cutoff = now - dt.timedelta(seconds=settings.RHCSA_JOB_STALE_SECONDS)
    recovered = 0
    for job in LabJob.objects.filter(status=Job.RUNNING, heartbeat_at__lt=cutoff).select_related("lab"):
        # Take it only if the heartbeat is still the old one, so two workers cannot both recover it.
        if not LabJob.objects.filter(pk=job.pk, status=Job.RUNNING, heartbeat_at=job.heartbeat_at).update(
                heartbeat_at=now):
            continue
        recovered += 1
        if job.cancel_requested:
            _fail(job, Job.CANCELLED, "Cancelled.")
        elif job.attempts < job.max_attempts:
            _requeue(job, "The worker stopped while running this.")
        else:
            _fail(job, Job.FAILED, "The worker stopped repeatedly while running this.")
    return recovered
