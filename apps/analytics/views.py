from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.accounts.services import (
    days_until_exam,
    get_profile,
    minutes_by_weekday,
    session_blocks,
    todays_minutes,
    weeks_until_exam_hours,
)
from apps.core.states import SkillState
from apps.curriculum.models import ExaminationObjective
from apps.curriculum.services import active_version, learning_path, skill_states
from apps.labs.services import current_lab


def _curriculum_summary():
    version = active_version()
    if not version:
        return {"version": None}
    path = learning_path(version)
    states = skill_states(version)
    return {
        "version": version,
        "objective_count": ExaminationObjective.objects.filter(category__version=version).count(),
        "skill_count": len(path),
        "categories": version.categories.prefetch_related("objectives"),
        "path": [(skill, states[skill.pk]) for skill in path[:5]],
        "ready_count": sum(state != SkillState.PREREQUISITE_REQUIRED for state in states.values()),
    }


@require_GET
def dashboard(request):
    profile = get_profile(request.user)
    today = timezone.localdate()
    per_day = minutes_by_weekday(profile)
    return render(request, "analytics/dashboard.html", {
        "active": "dashboard", "profile": profile, "today": today,
        "days_left": days_until_exam(profile, today),
        "study_hours": weeks_until_exam_hours(profile, today),
        "today_minutes": per_day[today.weekday()],
        "week_max": max(per_day) or 1,
        "planned_hours": round(sum(per_day) / 60, 1),
        "week": [(name, minutes, index == today.weekday()) for index, (name, minutes)
                 in enumerate(zip("MTWTFSS", per_day, strict=True))],
        "lab": current_lab(request.user),
        **_curriculum_summary(),
    })


@require_GET
def today(request):
    profile = get_profile(request.user)
    minutes = todays_minutes(profile)
    try:
        minutes = max(15, min(profile.max_session_minutes, int(request.GET.get("minutes", ""))))
    except ValueError:
        pass
    return render(request, "analytics/today.html", {
        "active": "today", "minutes": minutes,
        "options": [n for n in (15, 25, 45, 60, 90, 120) if n <= profile.max_session_minutes],
        "max_minutes": profile.max_session_minutes,
        "blocks": session_blocks(minutes, profile.focus_block_minutes, profile.break_minutes),
        **_curriculum_summary(),
    })
