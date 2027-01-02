import json
import secrets

from django.conf import settings
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.academy import content
from apps.core.middleware import policy_with_style_nonce
from apps.curriculum.models import Skill
from apps.curriculum.services import active_version
from apps.grading import observe, presenter
from apps.labs import services as labs
from apps.labs.models import LabEnvironment
from labd.guest import PORTS

from . import coverage, exam, exams, services, study, study_plan, visual_panel
from .families import FAMILIES, LEVELS, generate
from .models import Attempt, ExamSession, Note, Reflection

PORT_LABELS = {"serial": "Console", "tab1": "Terminal 2", "tab2": "Terminal 3"}


def _attempt(request, attempt_id):
    return get_object_or_404(Attempt.objects.select_related("lab"), pk=attempt_id, user=request.user)


@require_GET
def catalogue(request):
    wanted = request.GET.get("skill", "")
    matching = [e for e in coverage.catalogue() if wanted in e["skills"]] if wanted else []
    skill = Skill.objects.filter(version=active_version(), slug=wanted).first() if wanted else None
    return render(request, "exercises/catalogue.html", {
        "wanted": skill, "matching": [{**e, "title": generate(e["family"], e["level"], e["scenario"], 1).title,
                                       "area": FAMILIES[e["family"]].TITLE, "level_name": LEVELS[e["level"]]}
                                      for e in matching],
        "active": "exercises", "families": [(key, module.TITLE, LEVELS) for key, module in FAMILIES.items()],
        "current": services.open_attempt(request.user), "lab": labs.current_lab(request.user),
        "attempts": Attempt.objects.filter(user=request.user)[:12],
    })


@require_POST
def start(request):
    try:
        level = int(request.POST.get("level") or 0)
    except ValueError:
        level = 0
    try:
        attempt = services.start(request.user, request.POST.get("mode", ""), request.POST.get("family", ""),
                                 level, template=request.POST.get("template", "single"),
                                 scenario=request.POST.get("scenario") or None)
    except services.ExerciseError as exc:
        messages.error(request, str(exc))
        attempt = services.open_attempt(request.user)
        if attempt is None:
            return redirect("exercises:catalogue")
    return redirect("exercises:workspace", attempt.pk)


def _examples_context(attempt, name):
    """Command reference examples to type into a free practice machine. Never into an exercise."""
    command = content.commands().get(name) if not attempt.family else None
    if command is None:
        return {}
    lines = [line[2:] for example in command["examples"] for line in str(example["run"]).splitlines()
             if line.startswith("$ ")]
    return {"typed_command": command, "typed_examples": lines}


def _exam_context(attempt, exercise):
    if attempt.family != exam.FAMILY or exercise is None:
        return {}
    titles = [(number, part.title) for number, part in enumerate(exercise.parts, 1)]
    return {"exam_session": ExamSession.objects.filter(attempt=attempt).first(), "exam_tasks": titles,
            "exam_parts": list(enumerate(exercise.parts, 1))}


def _help_context(attempt, exercise):
    answered = {r.key: r for r in attempt.reflections.all()}
    hints = []
    if exercise:
        hints = [{"level": n, "text": text if n <= attempt.hint_level else "", "open": n <= attempt.hint_level,
                  "next": n == attempt.hint_level + 1, "solution": n == len(exercise.hints)}
                 for n, text in enumerate(exercise.hints, 1)]
    prompts = [(p, answered.get(p.key)) for p in exercise.prompts] if exercise else []
    guided = attempt.mode == Attempt.Mode.GUIDED
    loop, note, transfer = [], "", None
    if attempt.mode == Attempt.Mode.EXAM:
        hints, prompts = [], []
    elif exercise:
        loop = [(key, question, answered[key].response if key in answered else "")
                for key, question in services.LOOP_PROMPTS]
        found = Note.objects.filter(user=attempt.user, kind=Note.Kind.EXERCISE,
                                    key=f"{attempt.family}-{attempt.scenario}").first()
        note, transfer = found.text if found else "", services.transfer_target(attempt)
    return {"attempt": attempt, "exercise": exercise, "hints": hints, "prompts": prompts, "guided": guided,
            "loop": loop, "exercise_note": note, "note_key": f"{attempt.family}-{attempt.scenario}",
            "transfer": transfer,
            "show_concept": bool(exercise) and (guided or attempt.concept_viewed),
            "ratings": Reflection.Rating.choices, "open": attempt.is_open}


@require_GET
def workspace(request, attempt_id):
    attempt = services.sync(_attempt(request, attempt_id))
    exercise = services.exercise_for(attempt)
    lab = attempt.lab if attempt.lab and attempt.lab.status != LabEnvironment.Status.DESTROYED else None
    nonce = secrets.token_urlsafe(16)
    panel = presenter.panel(attempt, request.GET.get("submission"), request.GET.get("only") == "failed")
    response = render(request, "exercises/workspace.html", {
        "active": "exercises", "lab": lab, "nonce": nonce,
        "machines": list(lab.machines.all()) if lab else [],
        "ports": [(port, PORT_LABELS[port]) for port in PORTS],
        "terminal_available": bool(lab) and not lab.is_simulated,
        "graded": attempt.submissions.filter(kind="final", status="graded").exists(),
        **_help_context(attempt, exercise),
        **_exam_context(attempt, exercise),
        **_examples_context(attempt, request.GET.get("command", "")),
        **panel,
    })
    # The terminal library creates style elements; this page alone may run them, by nonce.
    response["Content-Security-Policy"] = policy_with_style_nonce(nonce)
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def status(request, attempt_id):
    attempt = services.sync(_attempt(request, attempt_id))
    lab = attempt.lab
    job = lab.jobs.first() if lab else None
    # Looking at the machine changes nothing, and the page must not reload when it ends.
    working = bool(job and job.is_active and job.operation != "observe")
    data = {"attempt": attempt.status, "setup": attempt.setup_state, "detail": attempt.setup_detail,
            "active_seconds": attempt.active_seconds, "lab": lab.status if lab else "destroyed",
            "lab_label": lab.get_status_display() if lab else "Ended",
            "busy": working, "progress": job.progress if working else "",
            "grading": working and job.operation in ("grade", "recover")}
    if lab and lab.status != LabEnvironment.Status.DESTROYED:
        data.update(study.idle_state(lab))
    return JsonResponse(data)


@require_POST
def study_report(request):
    try:
        body = json.loads(request.body[:500])
        attempt = Attempt.objects.filter(pk=int(body.get("attempt") or 0), user=request.user).select_related(
            "lab").first()
        on_break = bool(body.get("break"))
        kind = str(body.get("kind", ""))
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({"error": "Bad request."}, status=400)
    # A declared break holds off the idle shutdown but earns no study time.
    seconds = 0 if on_break else study.record(request.user, kind, attempt)
    if attempt and attempt.lab and attempt.is_open:
        study.keep_awake(attempt.lab)
    return JsonResponse({"credited": seconds, "active_seconds": attempt.active_seconds if attempt else 0})


@require_POST
def help_action(request, attempt_id, action):
    attempt = services.sync(_attempt(request, attempt_id))
    if attempt.mode == Attempt.Mode.EXAM:
        raise Http404
    error = ""
    try:
        if action == "hint":
            services.request_hint(attempt, int(request.POST.get("level") or 0),
                                  confirmed=request.POST.get("confirm") == "yes")
        elif action == "concept":
            services.view_concept(attempt)
        elif action == "predict":
            services.predict(attempt, request.POST.get("prediction", ""))
        elif action == "visual":
            services.view_visualizer(attempt)
        elif action == "reflect":
            services.reflect(attempt, request.POST.get("key", ""), request.POST.get("response", ""))
        elif action == "answer":
            services.answer(attempt, request.POST.get("key", ""), request.POST.get("response", ""))
        elif action == "rate":
            services.rate(attempt, request.POST.get("key", ""), int(request.POST.get("rating") or 0))
        else:
            raise Http404
    except services.ExerciseError as exc:
        error = str(exc)
    except ValueError:
        error = "Bad request."
    if not request.headers.get("HX-Request"):
        if error:
            messages.error(request, error)
        return redirect("exercises:workspace", attempt.pk)
    attempt.refresh_from_db()
    if action == "visual":
        return _visual(request, attempt, {}, error)
    template = {"hint": "_hints.html", "concept": "_concept.html", "predict": "_prediction.html",
                "reflect": "_loop.html"}.get(
        action, "_prompts.html")
    return render(request, f"exercises/{template}",
                  {**_help_context(attempt, services.exercise_for(attempt)), "error": error})


def _visual(request, attempt, params, error=""):
    context = visual_panel.context(attempt, services.exercise_for(attempt), params)
    response = render(request, "exercises/_visual.html", {**context, "error": error})
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def visual(request, attempt_id):
    attempt = services.sync(_attempt(request, attempt_id))
    if not request.headers.get("HX-Request"):
        return redirect("exercises:workspace", attempt.pk)
    return _visual(request, attempt, request.GET)


@require_POST
def observe_machine(request, attempt_id):
    attempt = services.sync(_attempt(request, attempt_id))
    error = ""
    if visual_panel.needs_consent(attempt):
        error = "Open the visualization first."
    else:
        try:
            observe.request(request.user, attempt)
        except observe.ObserveError as exc:
            error = str(exc)
    attempt = _attempt(request, attempt_id)
    if not request.headers.get("HX-Request"):
        if error:
            messages.error(request, error)
        return redirect("exercises:workspace", attempt.pk)
    return _visual(request, attempt, {"state": "current"}, error)


@require_POST
def control(request, attempt_id, action):
    attempt = services.sync(_attempt(request, attempt_id))
    lab = attempt.lab
    target = attempt
    try:
        if action == "reset":
            services.reset(request.user, attempt)
            messages.success(request, "Fresh machine, same problem." if settings.RHCSA_JOBS_INLINE
                             else "Rebuilding the machine.")
        elif action in {"retry", "variation"}:
            target = services.again(request.user, attempt, fresh=action == "variation")
        elif action in {"finish", "abandon"}:
            services.end(request.user, attempt, done=action == "finish")
            attempt.refresh_from_db()
            messages.success(request, f"Exercise ended. Recorded as: {attempt.get_status_display().lower()}."
                             if attempt.status in ("passed", "not_passed") else
                             "Recorded as completed without verification. Nothing was graded."
                             if action == "finish" else "Exercise ended.")
            return redirect("exercises:catalogue")
        elif action == "save" and lab:
            if lab.status in {"running", "paused"}:
                labs.perform(request.user, lab.id, "stop")
            messages.success(request, "Saved. The machine is powered off and its disks are kept until "
                                      "the lab expires.")
            return redirect("exercises:catalogue")
        elif action == "start" and lab:
            labs.perform(request.user, lab.id, "start")
        elif action == "extend" and lab:
            extended = study.extend(lab, settings.RHCSA_LAB_LIMITS["lifetime_minutes_max"])
            study.keep_awake(lab)
            return JsonResponse({"extended": extended, **study.idle_state(lab)})
        else:
            raise Http404
    except (services.ExerciseError, labs.LabError) as exc:
        messages.error(request, str(exc))
        target = services.open_attempt(request.user) or attempt
    return redirect("exercises:workspace", target.pk)


@require_GET
def exam_home(request):
    current = exams.running(request.user)
    return render(request, "exercises/exam.html", {
        "active": "exam", "current": current, "pass_percent": exam.PASS_PERCENT,
        "sizes": [(level, title, minutes, len(slots)) for level, (title, minutes, slots) in exam.SIZES.items()],
        "busy": bool(services.open_attempt(request.user) or labs.current_lab(request.user)),
        "past": Attempt.objects.filter(user=request.user, family=exam.FAMILY).order_by("-started_at")[:20]})


@require_POST
def exam_start(request):
    try:
        attempt = exams.start(request.user, int(request.POST.get("level") or 0),
                              int(request.POST.get("minutes") or 0) or None)
    except (ValueError, services.ExerciseError) as exc:
        messages.error(request, str(exc))
        return redirect("exercises:exam")
    return redirect("exercises:workspace", attempt.pk)


def _exam_attempt(request, attempt_id):
    attempt = _attempt(request, attempt_id)
    if attempt.family != exam.FAMILY:
        raise Http404
    return attempt


@require_GET
def exam_time(request, attempt_id):
    attempt = services.sync(_exam_attempt(request, attempt_id))
    session = get_object_or_404(ExamSession, attempt=attempt)
    return JsonResponse({"seconds_left": session.seconds_left(), "expired": session.expired})


@require_POST
def exam_mark(request, attempt_id):
    attempt = _exam_attempt(request, attempt_id)
    try:
        exams.mark(attempt, request.POST.get("field", ""), int(request.POST.get("number") or 0))
    except (ValueError, services.ExerciseError) as exc:
        messages.error(request, str(exc))
    return redirect("exercises:workspace", attempt.pk)


@require_POST
def exam_rate(request, attempt_id):
    attempt = _exam_attempt(request, attempt_id)
    try:
        exams.rate(attempt, int(request.POST.get("number") or 0), int(request.POST.get("value") or 0))
    except (ValueError, services.ExerciseError) as exc:
        messages.error(request, str(exc))
    return redirect("exercises:workspace", attempt.pk)


@require_GET
def exam_result(request, attempt_id):
    attempt = services.sync(_exam_attempt(request, attempt_id))
    exercise = services.exercise_for(attempt)
    submission = attempt.submissions.filter(kind="final", status="graded").order_by("-number").first()
    context = {"active": "exam", "attempt": attempt, "submission": submission, "pass_percent": exam.PASS_PERCENT,
               "session": ExamSession.objects.filter(attempt=attempt).first()}
    if submission and exercise:
        session = context["session"]
        plan = study_plan.build(exercise, submission.results, session.confidence if session else {})
        tasks = plan["tasks"]
        context["plan"] = plan
        percent = round(100 * submission.earned / submission.possible) if submission.possible else 0
        context.update(tasks=tasks, met=sum(t["met"] for t in tasks), percent=percent,
                       reached=percent >= exam.PASS_PERCENT and not submission.critical)
    return render(request, "exercises/exam_result.html", context)
