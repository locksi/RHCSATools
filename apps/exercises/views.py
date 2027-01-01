import json
import secrets

from django.conf import settings
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.core.middleware import policy_with_style_nonce
from apps.grading import observe, presenter
from apps.labs import services as labs
from apps.labs.models import LabEnvironment
from labd.guest import PORTS

from . import services, study, visual_panel
from .families import FAMILIES, LEVELS
from .models import Attempt, Note, Reflection

PORT_LABELS = {"serial": "Console", "tab1": "Terminal 2", "tab2": "Terminal 3"}


def _attempt(request, attempt_id):
    return get_object_or_404(Attempt.objects.select_related("lab"), pk=attempt_id, user=request.user)


@require_GET
def catalogue(request):
    return render(request, "exercises/catalogue.html", {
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
        error = "Open the picture first."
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
