from zlib import crc32

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.curriculum.services import active_version
from apps.exercises import services as exercises
from apps.exercises.families import generate_named
from apps.exercises.models import Note
from apps.labs import services as labs

from . import content, progress, typed
from .models import CommandMark, DrillAnswer, LessonProgress

PRACTICE = (("guided", "Guided exercise", "guided", "Hints and explanations are open. It counts as helped work."),
            ("solo", "On your own", "independent", "Hints stay closed until you ask. Unaided success is evidence."),
            ("transfer", "Somewhere unfamiliar", "independent", "The same idea where you have not met it before."))


def _skills(slugs):
    version = active_version()
    found = {s.slug: s for s in version.skills.filter(slug__in=slugs).prefetch_related("objectives")} if version else {}
    return [found[slug] for slug in slugs if slug in found]


def _note(user, kind, key):
    return Note.objects.filter(user=user, kind=kind, key=key).values_list("text", flat=True).first() or ""


@require_GET
def home(request):
    query = request.GET.get("q", "").strip()[:80]
    context = {"active": "academy", "query": query, "found": content.search(query) if query else None,
               "command_total": len(content.commands()), **progress.overview(request.user)}
    partial = request.headers.get("HX-Request") == "true" and not request.headers.get("HX-Boosted")
    return render(request, "academy/_results.html" if partial else "academy/home.html", context)


@require_GET
def lesson(request, slug):
    item = content.lessons().get(slug)
    if item is None:
        raise Http404
    record = progress.open_lesson(request.user, slug)
    done = progress.passed(request.user)
    ordered = list(content.lessons().values())
    at = ordered.index(item)
    skills = _skills(item["skills"])
    practice = []
    for key, label, mode, help_text in PRACTICE:
        exercise = generate_named(item["practice"][key])
        practice.append({"label": label, "mode": mode, "help": help_text, "exercise": exercise,
                         "passed": (exercise.family, exercise.scenario_key) in done})
    return render(request, "academy/lesson.html", {
        "active": "academy", "lesson": item, "record": record, "practice": practice, "skills": skills,
        "objectives": sorted({(o.code, o.text) for s in skills for o in s.objectives.all()}),
        "requires": [content.lessons()[r] for r in item["requires"]],
        "commands": [content.commands()[c] for c in item["commands"]],
        "cards": [{"key": f"{slug}:{n}", "question": q, "answer": a} for n, (q, a) in enumerate(item["recall"], 1)],
        "previous": ordered[at - 1] if at else None, "next": ordered[at + 1] if at + 1 < len(ordered) else None,
        "note": _note(request.user, Note.Kind.LESSON, slug),
        "explanation": _note(request.user, Note.Kind.EXPLAIN, slug),
        "busy": bool(exercises.open_attempt(request.user) or labs.current_lab(request.user))})


@require_POST
def update(request, slug):
    """Complete, reopen, bookmark, or remember the place reached."""
    if slug not in content.lessons():
        raise Http404
    record, _ = LessonProgress.objects.get_or_create(user=request.user, lesson=slug)
    action = request.POST.get("action", "")
    if action == "place" and request.POST.get("part") in progress.PARTS:
        LessonProgress.objects.filter(pk=record.pk).update(position=request.POST["part"])
        return HttpResponse(status=204)
    if action == "complete":
        record.completed_at = record.completed_at or timezone.now()
        messages.success(request, "Lesson completed. Only graded practice shows that you can do it.")
    elif action == "reopen":
        record.completed_at = None
    elif action == "bookmark":
        record.bookmarked = not record.bookmarked
        messages.success(request, "Bookmark added." if record.bookmarked else "Bookmark removed.")
    record.save()
    return redirect("academy:lesson", slug)


# --- commands ----------------------------------------------------------------

@require_GET
def library(request):
    query, topic = request.GET.get("q", "").strip()[:80], request.GET.get("topic", "")
    saved = request.GET.get("saved") == "1"
    marks = set(CommandMark.objects.filter(user=request.user).values_list("command", flat=True))
    found = content.search(query, limit=500)["commands"] if query else sorted(
        content.commands().values(), key=lambda c: c["name"])
    found = [{**c, "marked": c["name"] in marks} for c in found
             if (not topic or c["topic"] == topic) and (not saved or c["name"] in marks)]
    answers = DrillAnswer.objects.filter(user=request.user)
    context = {"active": "commands", "query": query, "topic": topic, "saved": saved, "found": found,
               "topics": list(dict.fromkeys(c["topic"] for c in content.commands().values())),
               "kinds": list(content.DRILLS.items()), "answered": answers.count(),
               "right": answers.filter(correct=True).count(), "total": len(content.commands())}
    partial = request.headers.get("HX-Request") == "true" and not request.headers.get("HX-Boosted")
    return render(request, "academy/_commands.html" if partial else "academy/commands.html", context)


@require_GET
def command(request, name):
    item = content.commands().get(name)
    if item is None:
        raise Http404
    attempt = exercises.open_attempt(request.user)
    return render(request, "academy/command.html", {
        "active": "commands", "command": item, "danger": content.DANGER[item["danger"]],
        "marked": CommandMark.objects.filter(user=request.user, command=name).exists(),
        "note": _note(request.user, Note.Kind.COMMAND, name), "skills": _skills(item["skills"]),
        "lessons": [x for x in content.lessons().values() if name in x["commands"]],
        "free": attempt if attempt and not attempt.family else None,
        "busy": bool(attempt or labs.current_lab(request.user))})


@require_POST
def mark(request, name):
    if name not in content.commands():
        raise Http404
    row, created = CommandMark.objects.get_or_create(user=request.user, command=name)
    if not created:
        row.delete()
    messages.success(request, "Bookmark added." if created else "Bookmark removed.")
    return redirect("academy:command", name)


def _next_drill(user, kind, topic, skip=""):
    """What was answered wrongly or longest ago comes first; what was never asked comes before both."""
    last = {}
    for row in DrillAnswer.objects.filter(user=user).order_by("at").values("drill", "correct", "at"):
        last[row["drill"]] = (1 if not row["correct"] else 2, row["at"].timestamp())
    library = content.commands()
    wanted = [d for d in content.drills().values() if (not kind or d["kind"] == kind)
              and (not topic or library[d["command"]]["topic"] == topic)]
    wanted = [d for d in wanted if d["key"] != skip] or wanted
    seed = timezone.localdate().toordinal()
    return min(wanted, key=lambda d: (*last.get(d["key"], (0, 0)), crc32(f"{seed}{d['key']}".encode())), default=None)


def practise(request):
    """One question at a time. What is typed is compared as text and never executed."""
    kind, topic = request.GET.get("kind", ""), request.GET.get("topic", "")
    context = {"active": "commands", "kind": kind, "topic": topic, "kinds": list(content.DRILLS.items()),
               "topics": list(dict.fromkeys(c["topic"] for c in content.commands().values()))}
    if request.method == "POST":
        drill = content.drills().get(request.POST.get("drill", ""))
        if drill is None:
            raise Http404
        answer = request.POST.get("answer", "").strip()[:300]
        item = content.commands()[drill["command"]]
        if "options" in drill:
            correct = answer == str(drill["answer"])
            shown = drill["options"][int(answer)] if answer.isdigit() and int(answer) < len(drill["options"]) else ""
            model = drill["options"][drill["answer"]]
        else:
            correct, shown, model = typed.matches(answer, drill["accept"], item), answer, drill["accept"][0]
        DrillAnswer.objects.create(user=request.user, drill=drill["key"], kind=drill["kind"], correct=correct)
        context.update(drill=drill, command=item, label=content.DRILLS[drill["kind"]], answered=True, correct=correct,
                       shown=shown, model=model, others=[] if "options" in drill else drill["accept"][1:],
                       again=f"{reverse('academy:practise')}?kind={kind}&topic={topic}&skip={drill['key']}")
    else:
        drill = _next_drill(request.user, kind, topic, request.GET.get("skip", ""))
        context.update(drill=drill, command=content.commands()[drill["command"]] if drill else None,
                       label=content.DRILLS[drill["kind"]] if drill else "")
    return render(request, "academy/practise.html", context)
