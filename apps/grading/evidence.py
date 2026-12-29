"""What grading results mean for learning. Implements docs/learning-design.md sections 2 to 4."""
import datetime as dt

from django.utils import timezone

from apps.accounts.services import get_profile
from apps.core.states import SATISFIES_PREREQUISITE, SkillState
from apps.curriculum.models import Skill
from apps.exercises.models import Attempt, HintUse

from . import engine
from .models import Evidence, Mistake, ReviewItem

LADDER = (1, 3, 7, 14, 30, 60)
UNAIDED = "no help"
DELAY_DAYS = 7


def record(submission, exercise):
    """Called once for each graded submission, inside its transaction."""
    final = submission.kind == submission.Kind.FINAL
    outcomes = engine.skill_outcomes(submission.results, final)
    attempt, today = submission.attempt, timezone.localdate()
    _journal(submission, final)
    rows = {e.skill: e for e in attempt.evidence.all()}
    for skill, outcome in outcomes.items():
        row = rows.get(skill)
        if row is None:
            _first(submission, exercise, skill, outcome, today)
            continue
        row.submission_count += 1
        row.hint_level = max(row.hint_level, submission.hint_level)
        row.active_seconds = submission.active_seconds
        if final:
            row.final_outcome, row.final_assistance = outcome, _assistance(submission)
            row.persistence = submission.persistence
        row.save()


def _assistance(submission):
    if submission.explained and submission.assistance == UNAIDED:
        return "some help"
    return submission.assistance


def _unaided(submission, today):
    """No help of any kind, on a problem not seen before."""
    attempt = submission.attempt
    if _assistance(submission) != UNAIDED or attempt.mode == Attempt.Mode.GUIDED:
        return False
    same = Attempt.objects.filter(user=submission.user, family=attempt.family, level=attempt.level,
                                  scenario=attempt.scenario).exclude(pk=attempt.pk)
    if same.filter(seed=attempt.seed, started_at__lt=attempt.started_at).exists():
        return False
    since = timezone.now() - dt.timedelta(hours=24)
    saw_solution = HintUse.objects.filter(attempt__in=same, level=5, requested_at__gt=since).exists()
    return not (saw_solution or same.filter(mode=Attempt.Mode.GUIDED, started_at__gt=since).exists())


def _first(submission, exercise, skill, outcome, today):
    attempt = submission.attempt
    final = submission.kind == submission.Kind.FINAL
    independent = outcome == "passed" and _unaided(submission, today)
    earlier = Evidence.objects.filter(user=submission.user, skill=skill).exclude(attempt=attempt)
    last_success = earlier.filter(final_outcome="passed").order_by("-local_date").first()
    met_before = Attempt.objects.filter(
        user=submission.user, family=attempt.family, scenario=attempt.scenario,
        started_at__lt=attempt.started_at).exclude(pk=attempt.pk).exists()
    Evidence.objects.create(
        user=submission.user, attempt=attempt, skill=skill, family=attempt.family, level=attempt.level,
        difficulty=attempt.difficulty, scenario=attempt.scenario, seed=attempt.seed,
        objectives=attempt.objectives, mode=attempt.mode, first_outcome=outcome,
        final_outcome=outcome if final else "", hint_level=submission.hint_level,
        assistance=_assistance(submission), final_assistance=_assistance(submission) if final else "",
        independent=independent,
        delayed=bool(independent and last_success and (today - last_success.local_date).days >= DELAY_DAYS),
        transfer=bool(independent and not met_before and earlier.filter(independent=True)
                      .exclude(scenario=attempt.scenario).exists()),
        persistence=submission.persistence, active_seconds=submission.active_seconds,
        verification=submission.verification, engine_version=submission.engine_version, local_date=today)
    _schedule(submission.user, skill, outcome, independent, today)


def _schedule(user, skill, outcome, independent, today):
    """Only the first retrieval of a skill on a date moves the ladder."""
    item = ReviewItem.objects.filter(user=user, skill=skill).first()
    if item and item.last_reviewed == today:
        return
    step, lapses = (item.step, item.lapses) if item else (0, 0)
    if outcome == "failed":
        step, lapses, reason = 0, lapses + bool(item), "Failed at the last attempt"
    elif independent:
        step, reason = min(step + 1, len(LADDER) - 1) if item else 0, "Retention check after an unaided pass"
    else:
        step, reason = max(step - 1, 0), "Passed with help; try it unaided"
    days = max(1, round(LADDER[step] * 0.85 ** lapses))
    exam = get_profile(user).exam_target_date
    if exam and exam > today:
        days = min(days, max(1, (exam - today).days // 3))
    ReviewItem.objects.update_or_create(user=user, skill=skill, defaults={
        "step": step, "lapses": lapses, "due": today + dt.timedelta(days=days), "last_reviewed": today,
        "reason": reason})


def _journal(submission, final):
    attempt, now = submission.attempt, timezone.now()
    failed, passed = {}, {}
    for entry in submission.results:
        key = f"{attempt.family}:{entry['concept']}"
        if entry["status"] == engine.FAIL:
            failed.setdefault(key, entry)
        elif entry["status"] == engine.PASS:
            passed.setdefault(key, entry)
    for key, entry in failed.items():
        values = {"requirement": entry["requirement"][:300], "observed": entry["observed"][:300],
                  "explanation": entry["explanation"][:400], "area": entry["area"][:80],
                  "skills": entry["skills"], "level": attempt.level, "last_seen": now, "clean_passes": 0}
        mistake = Mistake.objects.filter(user=submission.user, key=key).first()
        if mistake is None:
            Mistake.objects.create(user=submission.user, key=key, family=attempt.family,
                                   concept=entry["concept"], critical=entry["critical"], last_attempt=attempt,
                                   **values)
            continue
        if mistake.status == Mistake.Status.RESOLVED:
            mistake.status, mistake.resolved_at = Mistake.Status.OPEN, None
            mistake.recurrences += 1
        if mistake.last_attempt_id != attempt.pk:
            mistake.occurrences += 1
        mistake.last_attempt, mistake.critical = attempt, mistake.critical or entry["critical"]
        for name, value in values.items():
            setattr(mistake, name, value)
        mistake.save()
    if not (final and submission.passed):
        return
    # A concept is put right by a later passed exercise, not by fixing it after being told.
    for mistake in Mistake.objects.filter(user=submission.user, status=Mistake.Status.OPEN,
                                          key__in=passed.keys() - failed.keys()).exclude(last_attempt=attempt):
        mistake.clean_passes += 1
        needed = 2 if mistake.critical else 1
        if _unaided(submission, timezone.localdate()) or not mistake.critical:
            if mistake.clean_passes >= needed:
                mistake.status, mistake.resolved_at = Mistake.Status.RESOLVED, now
        mistake.last_attempt = attempt
        mistake.save()


# --- states ------------------------------------------------------------------

def gates(rows, critical_open: bool) -> dict:
    """The mastery gates for one skill's evidence, oldest first."""
    successes = [r for r in rows if r.independent]
    retrievals = rows[1:][-10:]  # the first ever result is the pretest
    good = sum(1 for r in retrievals if r.first_outcome == "passed" and r.hint_level == 0)
    return {
        "G1": len(successes) >= 5,
        "G2": len({(r.family, r.scenario) for r in successes}) >= 3,
        "G3": len({r.local_date for r in successes}) >= 3,
        "G4": len(retrievals) >= 5 and good / len(retrievals) >= 0.9,
        "G5": any(r.delayed for r in successes),
        "G6": any(r.transfer for r in successes),
        # A pass of a persistent requirement is only recorded after the reboot, so G7 is inherent.
        "G7": bool(successes),
        "G8": not critical_open,
    }


def state_of(rows, critical_open: bool, due, today) -> SkillState:
    successes = [r for r in rows if r.independent]
    independent = len(successes) >= 2 and len({(r.family, r.scenario) for r in successes}) >= 2
    recent = [r for r in rows if r.hint_level == 0][-3:]
    if critical_open or sum(r.first_outcome == "failed" for r in recent) >= 2:
        return SkillState.NEEDS_REMEDIATION
    if independent and due and due <= today:
        return SkillState.REVIEW_DUE
    met = gates(rows, critical_open)
    if all(met.values()):
        return SkillState.MASTERED
    if all(met[g] for g in ("G1", "G2", "G3", "G4", "G6", "G7")):
        return SkillState.AWAITING_RETENTION
    if independent:
        return SkillState.INDEPENDENT
    if any("passed" in (r.first_outcome, r.final_outcome) for r in rows):
        return SkillState.PRACTISING
    return SkillState.LEARNING


def _by_skill(user):
    rows: dict = {}
    for row in Evidence.objects.filter(user=user):
        rows.setdefault(row.skill, []).append(row)
    return rows


def skill_states(user, version) -> dict:
    """{skill primary key: state} from this learner's evidence."""
    rows = _by_skill(user)
    critical = {s for m in Mistake.objects.filter(user=user, status="open", critical=True) for s in m.skills}
    due = dict(ReviewItem.objects.filter(user=user).values_list("skill", "due"))
    opened = {s for skills in Attempt.objects.filter(user=user).values_list("skills", flat=True) for s in skills}
    today = timezone.localdate()
    states = {}
    for pk, slug in Skill.objects.filter(version=version).values_list("pk", "slug"):
        if slug in rows:
            states[pk] = state_of(rows[slug], slug in critical, due.get(slug), today)
        else:
            states[pk] = SkillState.INTRODUCED if slug in opened else SkillState.NOT_ASSESSED
    return states


def summary(user, version) -> dict:
    """Separate measures. None of them stands in for another."""
    rows = list(Evidence.objects.filter(user=user))
    states = skill_states(user, version).values() if version else []
    attempts = Attempt.objects.filter(user=user)
    return {
        "completed": attempts.filter(submissions__passed=True).distinct().count(),
        "assisted": len({r.skill for r in rows if r.final_outcome == "passed" and not r.independent}),
        "independent": len({r.skill for r in rows if r.independent}),
        "retained": len({r.skill for r in rows if r.delayed}),
        "transferred": len({r.skill for r in rows if r.transfer}),
        "mastered": sum(s == SkillState.MASTERED for s in states),
        "demonstrated": sum(s in SATISFIES_PREREQUISITE for s in states),
        "open_mistakes": Mistake.objects.filter(user=user, status="open").count(),
        "due_reviews": ReviewItem.objects.filter(user=user, due__lte=timezone.localdate()).count(),
    }
