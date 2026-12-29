"""Study time and lab idleness.

The browser reports, about every 30 seconds, that the learner did something in a
visible tab and what kind of thing. It sends no keystrokes or content. Terminal
output, heartbeats and background tabs never produce a report.
"""
import datetime as dt

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.labs.models import LabEnvironment, LabPolicy

from .models import Attempt, StudyClock, StudyInterval

MAX_CREDIT = 30  # seconds one report can be worth
EXTEND_MINUTES = 30


def record(user, kind, attempt=None, now=None) -> int:
    """Credit time since the last credit, at most MAX_CREDIT. Returns seconds credited."""
    if kind not in StudyInterval.Kind.values:
        return 0
    now = now or timezone.now()
    with transaction.atomic():
        clock, _ = StudyClock.objects.select_for_update().get_or_create(
            user=user, defaults={"credited_until": now - dt.timedelta(seconds=MAX_CREDIT)})
        start = max(clock.credited_until, now - dt.timedelta(seconds=MAX_CREDIT))
        seconds = int((now - start).total_seconds())
        if seconds <= 0:
            return 0
        clock.credited_until = start + dt.timedelta(seconds=seconds)
        clock.save(update_fields=["credited_until"])
        last = StudyInterval.objects.filter(user=user).first()
        # Join onto the previous interval when it is the same work, without crossing a local midnight.
        if (last and last.kind == kind and last.attempt_id == (attempt.pk if attempt else None)
                and (start - last.ended_at).total_seconds() < 2
                and timezone.localdate(last.started_at) == timezone.localdate(now)):
            last.ended_at, last.seconds = clock.credited_until, last.seconds + seconds
            last.save(update_fields=["ended_at", "seconds"])
        else:
            StudyInterval.objects.create(user=user, attempt=attempt, kind=kind, started_at=start,
                                         ended_at=clock.credited_until, seconds=seconds)
        if attempt:
            Attempt.objects.filter(pk=attempt.pk).update(active_seconds=attempt.active_seconds + seconds)
            attempt.active_seconds += seconds
    return seconds


def seconds_between(user, first_day, last_day) -> int:
    """Recorded study time over whole local days (the site's time zone), inclusive."""
    zone = timezone.get_current_timezone()
    start = dt.datetime.combine(first_day, dt.time.min, zone)
    end = dt.datetime.combine(last_day + dt.timedelta(days=1), dt.time.min, zone)
    return StudyInterval.objects.filter(user=user, started_at__gte=start, started_at__lt=end).aggregate(
        total=Sum("seconds"))["total"] or 0


def idle_state(lab, now=None) -> dict:
    now = now or timezone.now()
    idle_after = LabPolicy.load().limits["idle_minutes"] * 60
    return {"idle_seconds_left": max(0, int(idle_after - (now - lab.last_activity_at).total_seconds())),
            "lifetime_seconds_left": max(0, int((lab.expires_at - now).total_seconds()))}


def keep_awake(lab):
    LabEnvironment.objects.filter(pk=lab.pk).update(last_activity_at=timezone.now())


def extend(lab, lifetime_max_minutes: int, now=None) -> bool:
    """Give an active learner more time, never past the hard lifetime limit."""
    now = now or timezone.now()
    ceiling = lab.created_at + dt.timedelta(minutes=lifetime_max_minutes)
    wanted = min(ceiling, max(lab.expires_at, now) + dt.timedelta(minutes=EXTEND_MINUTES))
    if wanted <= lab.expires_at:
        return False
    lab.expires_at, lab.last_activity_at = wanted, now
    lab.save(update_fields=["expires_at", "last_activity_at"])
    return True
