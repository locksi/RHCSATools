"""Looking at a lab machine for the visualizers. Read-only, bounded, and a lab job of its own,
so it never runs while the same machine is being graded, reset or rebooted."""
import datetime as dt
import logging

from django.utils import timezone

from apps.exercises import services as exercises
from apps.exercises.models import Attempt
from apps.labs import services as labs
from apps.labs.models import LabEnvironment
from apps.labs.providers.base import ProviderError, VMRef

from . import schema
from .models import Observation

logger = logging.getLogger(__name__)
MIN_INTERVAL = dt.timedelta(seconds=5)
KEPT = 6  # per attempt


class ObserveError(Exception):
    pass


def probe_for(exercise) -> dict:
    """What the exercise is about, without the behaviour tests, plus the storage stack."""
    probe = {k: v for k, v in (exercise.probe if exercise else {}).items() if k != "sandbox"}
    return {**probe, "storage": True}


def refusal(attempt) -> str:
    if attempt.mode == Attempt.Mode.EXAM:
        return "Visualizations are not available under exam conditions."
    if not attempt.is_open:
        return "This exercise is over."
    lab = attempt.lab
    if lab is None or lab.status == LabEnvironment.Status.DESTROYED:
        return "The lab has ended."
    if lab.is_simulated:
        return "A simulated lab is not a Linux machine, so there is nothing to observe."
    if attempt.setup_state != Attempt.Setup.READY:
        return "The exercise is not ready yet."
    return ""


def request(user, attempt):
    if attempt.user_id != user.id:
        raise ObserveError("Unknown request.")
    reason = refusal(attempt)
    if reason:
        raise ObserveError(reason)
    latest = attempt.observations.first()
    if latest and timezone.now() - latest.taken_at < MIN_INTERVAL:
        raise ObserveError("The machine was looked at a few seconds ago.")
    exercises.touch(attempt)
    try:
        labs.perform(user, attempt.lab_id, "observe", {"attempt": attempt.pk})
    except labs.LabError as exc:
        raise ObserveError(str(exc)) from exc


def keep(attempt, facts, generation, kind=Observation.Kind.OBSERVED):
    Observation.objects.create(attempt=attempt, facts=facts, generation=generation, kind=kind)
    for old in list(attempt.observations.all())[KEPT:]:
        old.delete()


def run(lab, job, provider, context):
    attempt = Attempt.objects.filter(pk=job.params.get("attempt"), lab=lab).first()
    if attempt is None or refusal(attempt):
        return
    context.step("Reading the machine")
    machine = lab.machines.first()
    try:
        facts = schema.clean(provider.collect_facts(VMRef(str(lab.pk), machine.name),
                                                    probe_for(exercises.exercise_for(attempt))))
    except (ProviderError, ValueError) as exc:
        logger.warning("Lab %s could not be observed: %s", lab.pk, exc)
        return
    lab.refresh_from_db(fields=["generation"])
    keep(attempt, facts, lab.generation)


def failed(job, message):
    logger.warning("Observation of lab %s did not finish: %s", job.lab_id, message)
