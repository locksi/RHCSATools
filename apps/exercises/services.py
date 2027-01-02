"""Starting, helping with and ending practice attempts."""
import secrets

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.curriculum.models import Skill
from apps.curriculum.services import active_version
from apps.labs import services as labs
from apps.labs.models import LabEnvironment
from apps.labs.providers import get_provider
from apps.labs.providers.base import ProviderError

from . import exam
from .families import FAMILIES, generate, new_variation
from .models import Attempt, ExamSession, HintUse, Reflection

Status = Attempt.Status
FREE_TEMPLATES = ("single", "storage")


class ExerciseError(Exception):
    """A refusal with a message safe to show."""


def exercise_for(attempt):
    """Rebuild the problem from its seed. None for free practice or a retired exercise."""
    if not attempt.family:
        return None
    try:
        if attempt.family == exam.FAMILY:
            return exam.compose(attempt.level, attempt.seed)
        return generate(attempt.family, attempt.level, attempt.scenario, attempt.seed)
    except KeyError:
        return None


def open_attempt(user):
    attempt = Attempt.objects.filter(user=user, status__in=Attempt.OPEN).select_related("lab").first()
    if attempt:
        sync(attempt)
        if not attempt.is_open:
            return None
    return attempt


def sync(attempt):
    """Bring the attempt up to date with what happened to its lab."""
    if not attempt.is_open:
        return attempt
    lab = attempt.lab
    if lab is None or lab.status == LabEnvironment.Status.DESTROYED:
        # Destroyed from the lab page, by expiry, or by a failed build.
        if attempt.setup_state == Attempt.Setup.PENDING:
            return _finish(attempt, Status.INFRASTRUCTURE, lab.last_error if lab else "")
        return _finish(attempt, Status.ABANDONED)
    if attempt.setup_state == Attempt.Setup.PENDING and not lab.jobs.filter(status__in=["queued", "running"]).exists():
        if lab.status == LabEnvironment.Status.ERROR:
            attempt.setup_state = Attempt.Setup.FAILED
            return _finish(attempt, Status.INFRASTRUCTURE, lab.last_error)
        if lab.status == LabEnvironment.Status.RUNNING:
            attempt.setup_state = Attempt.Setup.SIMULATED if lab.is_simulated else Attempt.Setup.READY
            attempt.save(update_fields=["setup_state"])
            if attempt.family == exam.FAMILY:
                ExamSession.start_clock(attempt)
    return attempt


def _finish(attempt, status, detail=""):
    attempt.status, attempt.ended_at = status, timezone.now()
    attempt.setup_detail = (detail or attempt.setup_detail)[:300]
    attempt.save(update_fields=["status", "ended_at", "setup_state", "setup_detail"])
    return attempt


def touch(attempt):
    if attempt.status == Status.STARTED:
        Attempt.objects.filter(pk=attempt.pk, status=Status.STARTED).update(status=Status.IN_PROGRESS)
        attempt.status = Status.IN_PROGRESS


def image_for(exercise):
    """An image that records every package the exercise needs, or one with no record to check."""
    provider = get_provider()
    try:
        images = [i for i in provider.list_base_images() if i.validation != "checksum-mismatch"]
    except ProviderError as exc:
        raise ExerciseError(str(exc)) from exc
    if provider.is_simulated or not images:
        return None
    best = labs.choose_image(provider)
    missing = {}
    for image in sorted(images, key=lambda i: i.id != best.id):
        present = {line.split()[0] for line in image.packages}
        lacking = [p for p in exercise.packages if present and p not in present]
        if not lacking:
            return image
        missing[image.id] = lacking
    first, lacking = next(iter(missing.items()))
    raise ExerciseError(f"This exercise needs packages that the base image '{first}' does not have: "
                        f"{', '.join(lacking)}. Register a prepared image (see the base image guide).")


def _curriculum_objectives(skills):
    version = active_version()
    if not version:
        return []
    found = Skill.objects.filter(version=version, slug__in=skills).prefetch_related("objectives")
    return sorted({o.code for skill in found for o in skill.objectives.all()})


def start(user, mode, family="", level=0, scenario=None, seed=None, template="single", variation_of=None,
          previous=None):
    if mode not in Attempt.Mode.values:
        raise ExerciseError("Unknown mode.")
    exercise = None
    if mode != Attempt.Mode.FREE:
        if family == exam.FAMILY and mode == Attempt.Mode.EXAM and level in exam.SIZES:
            seed = secrets.randbelow(2 ** 31) if seed is None else seed
            exercise = exam.compose(level, seed)
        elif family not in FAMILIES or level not in FAMILIES[family].SCENARIOS:
            raise ExerciseError("Unknown exercise.")
        elif scenario is not None:
            if scenario not in FAMILIES[family].SCENARIOS[level]:
                raise ExerciseError("Unknown exercise.")
            seed = secrets.randbelow(2 ** 31) if seed is None else seed
            exercise = generate(family, level, scenario, seed)
        else:
            exercise = new_variation(family, level, previous)
        template = exercise.template
    elif template not in FREE_TEMPLATES:
        raise ExerciseError("Unknown machine type.")
    if open_attempt(user):
        raise ExerciseError("Finish or end your current exercise first.")
    if labs.current_lab(user):
        raise ExerciseError("End the current lab before starting an exercise.")
    image = image_for(exercise) if exercise else None
    try:
        with transaction.atomic():
            attempt = Attempt.objects.create(
                user=user, mode=mode, variation_of=variation_of,
                family=exercise.family if exercise else "", level=exercise.level if exercise else 0,
                scenario=exercise.scenario_key if exercise else "", seed=exercise.seed if exercise else 0,
                title=exercise.title if exercise else f"Free practice: {template} server",
                requirements=list(exercise.requirements) if exercise else [],
                difficulty=exercise.difficulty if exercise else "",
                skills=list(exercise.skills) if exercise else [],
                objectives=_curriculum_objectives(exercise.skills) if exercise else [])
    except IntegrityError:
        raise ExerciseError("Finish or end your current exercise first.") from None
    before = set(LabEnvironment.objects.filter(owner=user).values_list("pk", flat=True))
    error = None
    try:
        # The required commands travel with the setup, so the guest confirms them before the exercise is offered.
        setup = {"requires": list(exercise.requires), **exercise.setup} if exercise else None
        if exercise and exercise.others:
            setup["others"] = exercise.others
        labs.create_lab(user, template, start=True, setup=setup, image=image,
                        probe=exercise.probe if exercise else None)
    except labs.LabError as exc:
        error = str(exc)
    lab = LabEnvironment.objects.filter(owner=user).exclude(pk__in=before).first()
    if lab is None:  # refused before anything existed: there is no attempt to keep
        attempt.delete()
        raise ExerciseError(error or "The lab could not be created.")
    attempt.lab = lab
    attempt.environment_type, attempt.emulated = lab.environment_type, lab.emulated
    attempt.distro, attempt.distro_version = lab.distro, lab.distro_version
    attempt.save(update_fields=["lab", "environment_type", "emulated", "distro", "distro_version"])
    sync(attempt)
    if error:
        raise ExerciseError(error)
    if exercise:
        from apps.grading.evidence import start_practising  # grading imports exercises
        start_practising(user, attempt)
    return attempt


def request_hint(attempt, level, confirmed=False):
    """Hints open one level at a time. The complete solution needs an explicit yes."""
    exercise = exercise_for(attempt)
    if exercise is None or not attempt.is_open:
        raise ExerciseError("There are no hints here.")
    if attempt.mode == Attempt.Mode.EXAM:
        raise ExerciseError("No hints under exam conditions.")
    if level <= attempt.hint_level:
        return
    if level != attempt.hint_level + 1 or level > len(exercise.hints):
        raise ExerciseError("Hints open one level at a time.")
    if level == len(exercise.hints) and not confirmed:
        raise ExerciseError("Confirm that you want to see the complete solution.")
    touch(attempt)
    HintUse.objects.get_or_create(attempt=attempt, level=level)
    attempt.hint_level = level
    attempt.solution_viewed = level == len(exercise.hints)
    attempt.save(update_fields=["hint_level", "solution_viewed"])


def view_concept(attempt):
    if attempt.is_open and attempt.mode != Attempt.Mode.EXAM and exercise_for(attempt):
        touch(attempt)
        HintUse.objects.get_or_create(attempt=attempt, level=0)
        attempt.concept_viewed = True
        attempt.save(update_fields=["concept_viewed"])


def view_visualizer(attempt):
    """Seeing the machine drawn for you is help, so the attempt is no longer independent."""
    if attempt.is_open and attempt.mode != Attempt.Mode.EXAM and exercise_for(attempt):
        touch(attempt)
        attempt.visualizer_viewed = True
        attempt.save(update_fields=["visualizer_viewed"])


# The optional learning loop. Keys share the Reflection table with the exercise's own checkpoints.
LOOP_PROMPTS = (
    ("loop-changed", "What changed on the machine?"),
    ("loop-why", "Why did it change?"),
    ("loop-verify", "How would you verify it?"),
    ("loop-reboot", "What would happen after a reboot?"),
    ("loop-reverse", "How would you reverse the change?"),
    ("loop-explain", "Explain the concept in your own words."),
)


def reflect(attempt, key, response):
    if attempt.mode == Attempt.Mode.EXAM or key not in dict(LOOP_PROMPTS) or exercise_for(attempt) is None:
        raise ExerciseError("Unknown question.")
    if response.strip():
        Reflection.objects.update_or_create(attempt=attempt, key=key,
                                            defaults={"response": response.strip()[:2000]})


def transfer_target(attempt):
    """A different kind of problem that uses the same skills, for trying the idea somewhere new."""
    exercise = exercise_for(attempt)
    if exercise is None or exercise.parts:
        return None
    wanted, best = set(exercise.skills), None
    for level, scenarios in FAMILIES[attempt.family].SCENARIOS.items():
        for name in scenarios:
            if name == attempt.scenario:
                continue
            other = generate(attempt.family, level, name, 1)
            shared = len(wanted & set(other.skills))
            rank = (shared, -abs(level - attempt.level))
            if shared and (best is None or rank > best[0]):
                best = (rank, {"family": attempt.family, "level": level, "scenario": name, "title": other.title})
    return best[1] if best else None


def predict(attempt, text):
    if attempt.is_open and text.strip() and not attempt.prediction:
        touch(attempt)
        attempt.prediction = text.strip()[:2000]
        attempt.save(update_fields=["prediction"])


def answer(attempt, key, response):
    exercise = exercise_for(attempt)
    if exercise is None or key not in {p.key for p in exercise.prompts}:
        raise ExerciseError("Unknown question.")
    if len(response.strip()) < 10:
        raise ExerciseError("Write at least a sentence in your own words first.")
    # The first answer stands: recall after seeing the model answer would measure nothing.
    Reflection.objects.get_or_create(attempt=attempt, key=key, defaults={"response": response.strip()[:2000]})


def rate(attempt, key, rating):
    if rating not in Reflection.Rating.values:
        raise ExerciseError("Unknown rating.")
    Reflection.objects.filter(attempt=attempt, key=key, self_rating__isnull=True).update(self_rating=rating)


def _refuse_while_grading(attempt):
    if attempt.submissions.filter(status__in=["queued", "running"]).exists():
        raise ExerciseError("Grading is running. Wait for it to finish, or cancel it.")


def reset(user, attempt):
    """The same problem on a freshly built machine. Help already taken stays recorded."""
    if not attempt.is_open or attempt.lab is None:
        raise ExerciseError("This exercise is over.")
    _refuse_while_grading(attempt)
    attempt.reset_count += 1
    attempt.setup_state = Attempt.Setup.PENDING
    attempt.save(update_fields=["reset_count", "setup_state"])
    try:
        labs.perform(user, attempt.lab_id, "reset", {"start": True})  # boots and prepares again
    except labs.LabError as exc:
        raise ExerciseError(str(exc)) from exc
    finally:
        attempt.lab.refresh_from_db()
        sync(attempt)


def end(user, attempt, done):
    """Close the attempt and destroy its machine. A graded submission decides the outcome;
    without one, "done" is the learner's word, not a grade."""
    if attempt.is_open:
        _refuse_while_grading(attempt)
        graded = attempt.submissions.filter(kind="final", status="graded").order_by("-number").first()
        if graded:
            _finish(attempt, Status.PASSED if graded.passed else Status.NOT_PASSED)
        else:
            _finish(attempt, Status.UNVERIFIED if done else Status.ABANDONED)
    lab = attempt.lab
    if lab and lab.status != LabEnvironment.Status.DESTROYED:
        try:
            labs.perform(user, lab.id, "destroy")
        except labs.LabError as exc:
            raise ExerciseError(str(exc)) from exc


def again(user, attempt, fresh):
    """Retry the same problem, or take a fresh variation of it."""
    previous = exercise_for(attempt)
    if previous is None or attempt.family == exam.FAMILY:
        raise ExerciseError("That exercise is no longer available.")
    if attempt.is_open:
        end(user, attempt, done=False)
    if attempt.lab_id and LabEnvironment.objects.filter(pk=attempt.lab_id).exclude(status="destroyed").exists():
        raise ExerciseError("The old machine is still being removed. Try again in a moment.")
    values = {} if fresh else {"scenario": attempt.scenario, "seed": attempt.seed}
    return start(user, attempt.mode, attempt.family, attempt.level, variation_of=attempt,
                 previous=previous, **values)
