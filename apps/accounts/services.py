"""Profile and study-time rules. Plain functions so they can be tested without HTTP."""
import datetime as dt

from django.db import transaction
from django.utils import timezone

from .models import WEEKDAYS, LearnerProfile, StudyAvailability

# Six days, one day off, summing to the 24-hour default.
DEFAULT_MINUTES = [240, 240, 240, 240, 240, 240, 0]


@transaction.atomic
def get_profile(user):
    profile, created = LearnerProfile.objects.get_or_create(user=user)
    if created:
        StudyAvailability.objects.bulk_create(
            StudyAvailability(profile=profile, weekday=day, minutes=minutes)
            for day, minutes in enumerate(DEFAULT_MINUTES)
        )
    return profile


def minutes_by_weekday(profile):
    stored = {row.weekday: row.minutes for row in profile.availability.all()}
    return [stored.get(day, 0) for day in range(len(WEEKDAYS))]


def days_until_exam(profile, today=None):
    if not profile.exam_target_date:
        return None
    return (profile.exam_target_date - (today or timezone.localdate())).days


def session_blocks(total_minutes, focus, rest):
    """Split study time into focus blocks separated by breaks."""
    blocks, remaining = [], total_minutes
    while remaining > 0:
        length = min(focus, remaining)
        blocks.append(("focus", length))
        remaining -= length
        if remaining > rest:
            blocks.append(("break", rest))
            remaining -= rest
        else:
            break
    return blocks


def todays_minutes(profile, today=None):
    """Length of one session today: the default length, within today's availability."""
    today = today or timezone.localdate()
    available = minutes_by_weekday(profile)[today.weekday()]
    return min(available, profile.default_session_minutes, profile.max_session_minutes)


def weeks_until_exam_hours(profile, today=None):
    """Study hours available before the exam at the current weekly availability."""
    today = today or timezone.localdate()
    days = days_until_exam(profile, today)
    if days is None or days <= 0:
        return None
    per_day = minutes_by_weekday(profile)
    minutes = sum(per_day[(today + dt.timedelta(days=offset)).weekday()] for offset in range(days))
    return round(minutes / 60)
