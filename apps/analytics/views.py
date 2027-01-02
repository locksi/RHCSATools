import datetime as dt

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
from apps.curriculum.models import ExaminationObjective
from apps.curriculum.services import active_version, learning_path, recommended_skills, skill_states
from apps.exercises import coverage, study
from apps.exercises.models import Attempt
from apps.exercises.services import open_attempt
from apps.grading import evidence
from apps.grading.models import Evidence
from apps.labs.services import current_lab

from . import insights, planner


def _curriculum_summary(user):
    version = active_version()
    if not version:
        return {"version": None}
    path = learning_path(version)
    states = skill_states(version, user)
    practised = set(Evidence.objects.filter(user=user).values_list("skill", flat=True))
    objectives = set()
    for codes in Evidence.objects.filter(user=user, final_outcome="passed").values_list("objectives", flat=True):
        objectives.update(codes)
    categories = list(version.categories.prefetch_related("objectives__skills"))
    for category in categories:
        category.practised = sum(any(s.slug in practised for s in o.skills.all()) for o in category.objectives.all())
    return {
        "evidence": evidence.summary(user, version), "completed_objectives": len(objectives),
        "version": version,
        "objective_count": ExaminationObjective.objects.filter(category__version=version).count(),
        "skill_count": len(path),
        "categories": categories,
        "path": [(skill, states[skill.pk]) for skill in path[:5]],
        "suggested": next(iter(recommended_skills(version, states=states)), None),
    }


@require_GET
def dashboard(request):
    profile = get_profile(request.user)
    today = timezone.localdate()
    per_day = minutes_by_weekday(profile)
    extra = {}
    if active_version():
        extra = {
            "plan": planner.session_plan(request.user, todays_minutes(profile) or profile.default_session_minutes),
            "calibration": insights.calibration(request.user), "funnel": insights.funnel(request.user),
            "heatmap": insights.heatmap(request.user), "weak": insights.weakest(request.user),
            "mistakes": insights.recurring(request.user), **insights.retention_and_transfer(request.user),
        }
    return render(request, "analytics/dashboard.html", {
        **extra,
        "active": "dashboard", "profile": profile, "today": today,
        "days_left": days_until_exam(profile, today),
        "study_hours": weeks_until_exam_hours(profile, today),
        "today_minutes": per_day[today.weekday()],
        "week_max": max(per_day) or 1,
        "planned_hours": round(sum(per_day) / 60, 1),
        "week": [(name, minutes, index == today.weekday()) for index, (name, minutes)
                 in enumerate(zip("MTWTFSS", per_day, strict=True))],
        "lab": current_lab(request.user),
        "attempt": open_attempt(request.user),
        "recent": Attempt.objects.filter(user=request.user)[:4],
        "actual_today": study.seconds_between(request.user, today, today),
        "actual_hours": round(study.seconds_between(
            request.user, today - dt.timedelta(days=today.weekday()), today) / 3600, 1),
        **_curriculum_summary(request.user),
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
        "active": "today", "minutes": minutes, "profile": profile,
        "options": [n for n in planner.PRESETS if n <= profile.max_session_minutes],
        "max_minutes": profile.max_session_minutes,
        "blocks": session_blocks(minutes, profile.focus_block_minutes, profile.break_minutes),
        "plan": planner.session_plan(request.user, minutes) if minutes else None,
        "days_left": days_until_exam(profile),
        "weak": insights.weakest(request.user) if active_version() else [],
        "mistakes": insights.recurring(request.user),
        **_curriculum_summary(request.user),
    })


@require_GET
def coverage_page(request):
    version = active_version()
    return render(request, "analytics/coverage.html", {
        "active": "dashboard", "report": coverage.report(version) if version else None})
