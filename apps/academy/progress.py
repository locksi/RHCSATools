"""Where a learner is in the course. None of this is evidence of skill."""
from django.utils import timezone

from apps.grading.models import Submission

from . import content
from .models import LessonProgress

PARTS = ("learn", "see", "fix", "remember", "practise")


def records(user) -> dict:
    return {p.lesson: p for p in LessonProgress.objects.filter(user=user)}


def passed(user) -> set:
    """(family, scenario) pairs with a graded pass."""
    return set(Submission.objects.filter(user=user, passed=True).values_list("attempt__family", "attempt__scenario"))


def status(lesson, record, done) -> dict:
    wanted = [tuple(ref.split("/", 1)) for ref in lesson["practice"].values()]
    return {"opened": record is not None, "completed": bool(record and record.completed_at),
            "bookmarked": bool(record and record.bookmarked), "position": record.position if record else "",
            "practised": sum(ref in done for ref in wanted), "practice_total": len(wanted)}


def overview(user) -> dict:
    found, done = records(user), passed(user)
    modules = []
    for module in content.modules():
        rows = [{**lesson, **status(lesson, found.get(lesson["id"]), done)} for lesson in module["lessons"]]
        modules.append({**module, "rows": rows, "completed": sum(r["completed"] for r in rows)})
    rows = [r for m in modules for r in m["rows"]]
    started = [p for p in found.values() if not p.completed_at and p.lesson in content.lessons()]
    resume = max(started, key=lambda p: p.last_opened_at, default=None)
    return {"modules": modules, "total": len(rows), "completed": sum(r["completed"] for r in rows),
            "practised": sum(bool(r["practised"]) for r in rows),
            "bookmarks": [r for r in rows if r["bookmarked"]],
            "resume": next((r for r in rows if resume and r["id"] == resume.lesson), None),
            # The next one in the recommended order. It is advice: no lesson is ever locked.
            "suggested": next((r for r in rows if not r["completed"]), None)}


def open_lesson(user, slug) -> LessonProgress:
    record, _ = LessonProgress.objects.get_or_create(user=user, lesson=slug)
    record.last_opened_at = timezone.now()
    record.save(update_fields=["last_opened_at"])
    return record
