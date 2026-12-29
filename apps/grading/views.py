from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.curriculum.models import Skill
from apps.curriculum.services import active_version
from apps.exercises import services as exercises
from apps.exercises.families import FAMILIES
from apps.exercises.models import Attempt
from apps.labs import services as labs

from . import presenter, services
from .models import Mistake, ReviewItem


def _attempt(request, attempt_id):
    return get_object_or_404(Attempt.objects.select_related("lab"), pk=attempt_id, user=request.user)


def _back(attempt):
    return redirect(reverse("exercises:workspace", args=[attempt.pk]) + "#grading")


@require_POST
def submit(request, attempt_id):
    attempt = exercises.sync(_attempt(request, attempt_id))
    try:
        services.submit(request.user, attempt, request.POST.get("kind", ""))
    except services.GradingError as exc:
        messages.error(request, str(exc))
    return _back(attempt)


@require_POST
def cancel(request, attempt_id):
    attempt = _attempt(request, attempt_id)
    job = attempt.lab.jobs.filter(operation="grade", status__in=["queued", "running"]).first() if attempt.lab else None
    if job:
        try:
            labs.cancel(request.user, job.pk)
        except labs.LabError as exc:
            messages.error(request, str(exc))
    return _back(attempt)


@require_POST
def explain(request, attempt_id, number):
    """Asking why is help, and is recorded as such."""
    attempt = _attempt(request, attempt_id)
    submission = get_object_or_404(attempt.submissions, number=number)
    if attempt.mode != Attempt.Mode.EXAM:
        submission.explained = True
        submission.save(update_fields=["explained"])
    return _back(attempt)


@require_POST
def recover(request, attempt_id):
    attempt = exercises.sync(_attempt(request, attempt_id))
    try:
        services.recover(request.user, attempt)
        messages.success(request, "The disks are back to how they were just before the grading reboot.")
    except services.GradingError as exc:
        messages.error(request, str(exc))
    return _back(attempt)


@require_GET
def compare(request):
    """Two attempts at the same kind of problem, side by side."""
    graded = Attempt.objects.filter(user=request.user, submissions__status="graded").distinct()
    chosen = []
    for name in ("a", "b"):
        value = request.GET.get(name, "")
        if value.isdigit():
            chosen.append(get_object_or_404(Attempt, pk=int(value), user=request.user))
    sides = [(a, a.submissions.filter(status="graded").order_by("-number").first()) for a in chosen]
    rows = []
    if len(sides) == 2 and all(s for _, s in sides):
        rows = presenter.compare(sides[0][1].results, sides[1][1].results)
    return render(request, "grading/compare.html", {
        "active": "exercises", "attempts": graded[:40], "sides": sides, "rows": rows})


def _skill_titles():
    version = active_version()
    return dict(Skill.objects.filter(version=version).values_list("slug", "title")) if version else {}


@require_GET
def mistakes(request):
    titles = _skill_titles()
    found = list(Mistake.objects.filter(user=request.user))
    for item in found:
        item.skill_titles = [(slug, titles.get(slug, slug)) for slug in item.skills]
        item.family_title = FAMILIES[item.family].TITLE if item.family in FAMILIES else item.family
    return render(request, "grading/mistakes.html", {
        "active": "mistakes", "open_items": [m for m in found if m.status == "open"],
        "resolved": [m for m in found if m.status == "resolved"],
        "busy": bool(exercises.open_attempt(request.user) or labs.current_lab(request.user))})


@require_POST
def cause(request, mistake_id):
    mistake = get_object_or_404(Mistake, pk=mistake_id, user=request.user)
    mistake.cause = request.POST.get("cause", "").strip()[:1000]
    mistake.save(update_fields=["cause"])
    return redirect("grading:mistakes")


def _exercise_for_skill(user, skill):
    """The family and level to practise a skill with: the one last attempted."""
    last = user.evidence.filter(skill=skill).order_by("-created_at").first()
    return (last.family, last.level) if last and last.family in FAMILIES else None


@require_GET
def reviews(request):
    titles, today = _skill_titles(), timezone.localdate()
    items = list(ReviewItem.objects.filter(user=request.user))
    for item in items:
        item.title = titles.get(item.skill, item.skill)
        item.practice = _exercise_for_skill(request.user, item.skill)
        item.is_due = item.due <= today
    return render(request, "grading/reviews.html", {
        "active": "reviews", "due": [i for i in items if i.is_due], "later": [i for i in items if not i.is_due],
        "busy": bool(exercises.open_attempt(request.user) or labs.current_lab(request.user))})
