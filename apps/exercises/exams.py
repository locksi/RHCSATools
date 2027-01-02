"""Starting, timing and finishing mock exams."""

from django.db import transaction

from apps.grading import services as grading

from . import exam, services
from .models import Attempt, ExamSession

MIN_MINUTES, MAX_MINUTES = 15, 240


def start(user, level: int, minutes: int | None = None, seed: int | None = None):
    if level not in exam.SIZES:
        raise services.ExerciseError("Unknown exam.")
    minutes = minutes or exam.SIZES[level][1]
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise services.ExerciseError(f"Choose between {MIN_MINUTES} and {MAX_MINUTES} minutes.")
    with transaction.atomic():
        attempt = services.start(user, Attempt.Mode.EXAM, exam.FAMILY, level, seed=seed)
        ExamSession.objects.get_or_create(attempt=attempt, defaults={"minutes": minutes})
    if attempt.setup_state != Attempt.Setup.PENDING:
        ExamSession.start_clock(attempt)
    return attempt


def running(user):
    """The exam under way, if there is one: instructional material is closed while it runs."""
    attempt = Attempt.objects.filter(user=user, family=exam.FAMILY, status__in=Attempt.OPEN).first()
    if attempt is None or attempt.submissions.filter(kind="final", status="graded").exists():
        return None
    return attempt


def enforce(user) -> bool:
    """Submit the work as it stands once time is up. True if the exam has expired."""
    attempt = running(user)
    if attempt is None:
        return False
    services.sync(attempt)
    session = ExamSession.objects.filter(attempt=attempt).first()
    if session is None or session.deadline is None or session.seconds_left() > 0:
        return False
    if not session.expired:
        session.expired = True
        session.save(update_fields=["expired"])
    if attempt.is_open and not attempt.submissions.filter(status__in=["queued", "running"]).exists():
        try:
            grading.submit(user, attempt, "final")
        except grading.GradingError:
            pass  # tried again on the next request or by expire_exams
    return True


def rate(attempt, number: int, value: int):
    """How sure the learner is about a task. Recorded before marking, and never part of the marks."""
    if not attempt.is_open or not 1 <= number <= 20 or not 1 <= value <= 5:
        raise services.ExerciseError("Unknown rating.")
    session = ExamSession.objects.get(attempt=attempt)
    session.confidence = {**session.confidence, str(number): value}
    session.save(update_fields=["confidence"])


def expire_all() -> int:
    """For the worker: exams whose learner has gone away are still submitted on time."""
    waiting = Attempt.objects.filter(family=exam.FAMILY, status__in=Attempt.OPEN).select_related("user")
    return sum(enforce(attempt.user) for attempt in waiting)


def mark(attempt, field: str, number: int):
    """Flag a task, or tick it as done."""
    session = ExamSession.objects.get(attempt=attempt)
    if field not in ("flags", "done") or not 1 <= number <= 20:
        raise services.ExerciseError("Unknown task.")
    values = set(getattr(session, field))
    setattr(session, field, sorted(values ^ {number}))
    session.save(update_fields=[field])
