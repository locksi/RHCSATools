"""Submitting work and running the grader. Grading is a lab job, so nothing else can
change the machine while it runs."""
import logging
import time

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.exercises import services as exercises
from apps.exercises.models import Attempt
from apps.labs import services as labs
from apps.labs.models import LabEnvironment, LabSnapshot
from apps.labs.providers.base import ProviderError, VMRef, VMState

from . import engine, evidence, observe, schema
from .models import Observation, Submission

logger = logging.getLogger(__name__)
Status = Submission.Status
Persistence = Submission.Persistence
CHECKPOINT = "pregrade"
COLLECT_TRIES = 3


class GradingError(Exception):
    """A refusal with a message safe to show."""


def refusal(attempt, kind) -> str:
    """Why this attempt cannot be graded right now; empty when it can."""
    exercise = exercises.exercise_for(attempt)
    if exercise is None:
        return "Free practice is not graded."
    if not attempt.is_open:
        return "This exercise is over."
    lab = attempt.lab
    if lab is None or lab.status == LabEnvironment.Status.DESTROYED:
        return "The lab has ended."
    if lab.is_simulated:
        return "A simulated lab is not a Linux machine, so there is nothing to grade."
    if attempt.setup_state != Attempt.Setup.READY:
        return "The exercise is not ready yet."
    if lab.status not in (LabEnvironment.Status.RUNNING, LabEnvironment.Status.ERROR):
        return "Start the machine first."
    if attempt.mode == Attempt.Mode.EXAM:
        if kind == Submission.Kind.CHECK:
            return "Exam conditions: there is one submission and no checking first."
        if attempt.submissions.filter(kind=Submission.Kind.FINAL, status=Status.GRADED).exists():
            return "Exam conditions: this exercise has been submitted."
    return ""


def submit(user, attempt, kind, confidence=None) -> Submission:
    if kind not in Submission.Kind.values or attempt.user_id != user.id:
        raise GradingError("Unknown request.")
    reason = refusal(attempt, kind)
    if reason:
        raise GradingError(reason)
    lab = attempt.lab
    machine = lab.machines.first()
    exercises.touch(attempt)
    try:
        with transaction.atomic():
            number = (attempt.submissions.values_list("number", flat=True).first() or 0) + 1
            submission = Submission.objects.create(
                user=user, attempt=attempt, number=number, kind=kind, progress="Waiting to start",
                lab_id=lab.pk, machine_id=machine.pk, generation=lab.generation, mode=attempt.mode,
                hint_level=attempt.hint_level, assistance=attempt.assistance,
                confidence=confidence if confidence in (1, 2, 3, 4, 5) else None,
                active_seconds=attempt.active_seconds, engine_version=engine.VERSION)
    except IntegrityError:
        raise GradingError("Grading is already running for this exercise.") from None
    try:
        labs.perform(user, lab.pk, "grade", {"submission": submission.pk})
    except labs.LabError as exc:
        submission.refresh_from_db()
        if submission.status == Status.QUEUED:  # refused: it never ran, so it is not part of the history
            submission.delete()
        raise GradingError(str(exc)) from exc
    submission.refresh_from_db()
    return submission


def _current(submission, lab) -> bool:
    """Is this still the machine the learner asked about?"""
    lab.refresh_from_db(fields=["generation", "status"])
    return (lab.generation == submission.generation and lab.status != LabEnvironment.Status.DESTROYED
            and lab.machines.filter(pk=submission.machine_id).exists())


def _progress(submission, context, message):
    submission.progress = message
    Submission.objects.filter(pk=submission.pk).update(progress=message)
    context.step(message)


def _collect(provider, ref, probe, context):
    """A few tries: a busy guest may be slow to answer."""
    for number in range(COLLECT_TRIES):
        try:
            return schema.clean(provider.collect_facts(ref, probe))
        except (ProviderError, ValueError) as exc:
            logger.warning("Fact collection failed for lab %s: %s", ref.lab_id, exc)
            if number + 1 < COLLECT_TRIES:
                time.sleep(settings.RHCSA_BOOT_POLL_SECONDS)
                context.check()
    return None


def _close(submission, status, message=""):
    submission.status, submission.finished_at, submission.progress = status, timezone.now(), ""
    submission.message = message[:300]
    submission.save()


def run_grading(lab, job, provider, context):
    submission = Submission.objects.select_related("attempt", "user").filter(pk=job.params.get("submission"),
                                                                             lab_id=lab.pk).first()
    if submission is None or submission.status not in Submission.ACTIVE:
        return
    if submission.attempt.user_id != lab.owner_id or not _current(submission, lab):
        _close(submission, Status.SUPERSEDED, "The machine was replaced before grading started.")
        return
    attempt = submission.attempt
    exercise = exercises.exercise_for(attempt)
    checks = list(exercise.checks)
    submission.status = Status.RUNNING
    submission.save(update_fields=["status"])
    ref = VMRef(lab_id=str(lab.pk), name=lab.machines.get(pk=submission.machine_id).name)

    _progress(submission, context, "Examining the running machine")
    facts = None
    try:
        if provider.inspect_vm(ref).state != VMState.RUNNING:  # a grading that was interrupted mid-reboot
            _boot(provider, ref, lab, context)
        facts = _collect(provider, ref, exercise.probe, context)
    except ProviderError as exc:
        logger.warning("Grading could not reach lab %s: %s", lab.pk, exc)
    submission.results = engine.current_stage(checks, facts, lab.baseline,
                                              "the machine could not be examined")
    reboot = exercise.needs_reboot and submission.kind == Submission.Kind.FINAL
    submission.persistence = Persistence.NOT_RUN if exercise.needs_reboot else Persistence.NOT_REQUIRED
    submission.save(update_fields=["results", "persistence"])

    message = ""
    if facts is not None and submission.mode != Attempt.Mode.EXAM:
        observe.keep(submission.attempt, facts, lab.generation)  # for the visualizers
    if reboot and facts is not None:
        message = _verify_after_reboot(submission, provider, ref, lab, context, exercise, checks, facts)

    if not _current(submission, lab):
        _close(submission, Status.SUPERSEDED, "The machine changed while it was being graded.")
        return
    totals = engine.score(submission.results)
    submission.earned, submission.possible = totals["earned"], totals["possible"]
    submission.critical = totals["critical"]
    submission.passed = submission.kind == Submission.Kind.FINAL and totals["passed"] and not totals["critical"]
    # A failure that was seen stands even if something else could not be examined.
    graded = facts is not None and (totals["complete"] or submission.kind == Submission.Kind.CHECK)
    if not graded and not message:
        message = ("Part of the machine could not be examined. Nothing was counted against you; "
                   "submit again.")
    with transaction.atomic():
        _close(submission, Status.GRADED if graded else Status.INCOMPLETE, message)
        if graded:
            evidence.record(submission, exercise)


def _boot(provider, ref, lab, context) -> str:
    """Start and wait for a login prompt or emergency mode. "" means neither was seen in time."""
    if provider.inspect_vm(ref).state != VMState.RUNNING:
        provider.start_vm(ref)
    deadline = min(context.deadline, time.monotonic() + settings.RHCSA_BOOT_TIMEOUT_SECONDS)
    while time.monotonic() < deadline:
        state = provider.boot_state(ref)
        if state in ("login", "emergency"):
            return state
        time.sleep(settings.RHCSA_BOOT_POLL_SECONDS)
        context.check()
    return ""


def _verify_after_reboot(submission, provider, ref, lab, context, exercise, checks, before) -> str:
    """Power off, checkpoint, boot, look again. Never changes anything inside the guest."""
    results = submission.results
    try:
        _progress(submission, context, "Shutting the machine down")
        provider.stop_vm(ref)
        _progress(submission, context, "Saving a recovery checkpoint")
        try:
            provider.create_checkpoint(ref, CHECKPOINT)
            submission.checkpoint = True
            LabSnapshot.objects.update_or_create(machine_id=submission.machine_id, name=CHECKPOINT)
        except ProviderError as exc:
            logger.warning("No pre-grading checkpoint for lab %s: %s", lab.pk, exc)
        _progress(submission, context, "Rebooting and waiting for a login prompt")
        state = _boot(provider, ref, lab, context)
        if state == "emergency":
            submission.persistence = engine.reboot_without_evidence(results, boot_failed=True)
            return ("The machine did not finish booting. Open the console terminal and log in as root to "
                    "repair it. Your work has not been changed.")
        if state != "login":
            submission.persistence = engine.reboot_without_evidence(results, boot_failed=False)
            return ("No login prompt appeared in time. This may be the virtual machine rather than your "
                    "work, so it was not counted. Look at the console, then submit again.")
        _progress(submission, context, "Examining the rebooted machine")
        facts = None
        deadline = min(context.deadline, time.monotonic() + settings.RHCSA_BOOT_TIMEOUT_SECONDS)
        while facts is None and time.monotonic() < deadline:  # the agent starts after the login prompt
            facts = _collect(provider, ref, exercise.probe, context)
        if facts is None or facts["boot_id"] == before["boot_id"]:
            submission.persistence = engine.reboot_without_evidence(results, boot_failed=False)
            return ("The machine could not be examined after the reboot. Nothing was counted against you."
                    if facts is None else "The machine did not actually reboot. Submit again.")
        submission.persistence = engine.reboot_stage(checks, results, facts, lab.baseline)
        if submission.mode != Attempt.Mode.EXAM:
            observe.keep(submission.attempt, facts, lab.generation, Observation.Kind.POST_REBOOT)
    except ProviderError as exc:
        logger.warning("Reboot verification failed for lab %s: %s", lab.pk, exc)
        submission.persistence = engine.reboot_without_evidence(results, boot_failed=False)
        return "The lab host could not complete the reboot. Nothing was counted against you."
    return ""


def grading_failed(job, message):
    """The job was cancelled, timed out or crashed. No marks either way."""
    submission = Submission.objects.filter(pk=job.params.get("submission")).first()
    if submission is None or not submission.is_active:
        return
    submission.results = []
    _close(submission, Status.CANCELLED if job.status == "cancelled" else Status.INCOMPLETE,
           "Grading was cancelled." if job.status == "cancelled"
           else "Grading did not finish. Nothing was counted against you.")
    lab = job.lab
    if lab.status == LabEnvironment.Status.RUNNING:  # it may have been interrupted while powered off
        try:
            provider = labs.get_provider(lab.provider, lab.host)
            for machine in lab.machines.all():
                ref = VMRef(lab_id=str(lab.pk), name=machine.name)
                if provider.inspect_vm(ref).state == VMState.STOPPED:
                    provider.start_vm(ref)
        except ProviderError as exc:
            logger.warning("Lab %s could not be started again: %s", lab.pk, exc)


def recover(user, attempt):
    """Put back the disks as they were just before the last grading reboot."""
    if not attempt.is_open or attempt.user_id != user.id or attempt.lab is None:
        raise GradingError("This exercise is over.")
    if not LabSnapshot.objects.filter(machine__lab=attempt.lab, name=CHECKPOINT).exists():
        raise GradingError("There is no checkpoint from before a grading reboot.")
    try:
        labs.perform(user, attempt.lab_id, "recover")
    except labs.LabError as exc:
        raise GradingError(str(exc)) from exc


def run_recovery(lab, job, provider, context):
    for machine in lab.machines.all():
        ref = VMRef(lab_id=str(lab.pk), name=machine.name)
        context.step("Powering off")
        if provider.inspect_vm(ref).state != VMState.STOPPED:
            provider.stop_vm(ref, force=True)
        context.step("Restoring the checkpoint from before grading")
        provider.restore_checkpoint(ref, CHECKPOINT)
        LabEnvironment.objects.filter(pk=lab.pk).update(generation=lab.generation + 1)
        context.step("Starting the machine")
        _boot(provider, ref, lab, context)
    LabEnvironment.objects.filter(pk=lab.pk).update(status=LabEnvironment.Status.RUNNING, last_error="")


def recovery_failed(job, message):
    logger.warning("Recovery of lab %s failed: %s", job.lab_id, message)
