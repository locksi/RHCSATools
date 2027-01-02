"""What grading results mean for learning. Implements docs/learning-design.md sections 2 to 4."""
import datetime as dt

from django.utils import timezone

from apps.accounts.models import parse_intervals
from apps.accounts.services import get_profile
from apps.core.states import SATISFIES_PREREQUISITE, SkillState
from apps.curriculum.models import Skill
from apps.exercises.models import Attempt, HintUse

from . import engine
from .models import Evidence, Mistake, ReviewItem

UNAIDED = "no help"
DELAY_DAYS = 7  # the retention gate; configuring the intervals does not change it
LEVEL_FACTOR = {1: 0.85, 2: 1.0, 3: 1.15}  # harder work that went well can wait a little longer
CONFIDENT, DOUBTFUL = 4, 2


def _origin(attempt, exercise, skill=None, key=None):
    """The family, level, scenario and seed that evidence belongs to. In a composite exercise each result
    belongs to its own task, so that it counts like practice of that problem."""
    for number, part in enumerate(exercise.parts, 1):
        wanted = (key or "").startswith(f"t{number}.") if key is not None else any(
            skill in check.skills for check in part.checks)
        if wanted:
            return part.family, part.level, part.scenario_key, part.seed, part.difficulty
    return attempt.family, attempt.level, attempt.scenario, attempt.seed, attempt.difficulty


def record(submission, exercise):
    """Called once for each graded submission, inside its transaction."""
    final = submission.kind == submission.Kind.FINAL
    outcomes = engine.skill_outcomes(submission.results, final)
    attempt, today = submission.attempt, timezone.localdate()
    _journal(submission, final, exercise)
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


def start_practising(user, attempt):
    """Working on the same kind of problem again is practising it, not yet putting it right."""
    Mistake.objects.filter(user=user, family=attempt.family,
                           status__in=[Mistake.Status.OPEN, Mistake.Status.RECURRING]).update(
        status=Mistake.Status.PRACTISING)


def _assistance(submission):
    if submission.explained and submission.assistance == UNAIDED:
        return "some help"
    return submission.assistance


def _unaided(submission, today):
    """No help of any kind, on a problem not seen before."""
    attempt = submission.attempt
    if _assistance(submission) != UNAIDED or attempt.mode == Attempt.Mode.GUIDED:
        return False
    # An earlier check or submission that showed what was wrong was help, whatever it is called.
    earlier = attempt.submissions.filter(number__lt=submission.number, status="graded")
    if any(r["status"] == engine.FAIL for s in earlier for r in s.results):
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
    family, level, scenario, seed, difficulty = _origin(attempt, exercise, skill=skill)
    met_before = Evidence.objects.filter(user=submission.user, family=family, scenario=scenario).exclude(
        attempt=attempt).exists() or Attempt.objects.filter(
        user=submission.user, family=family, scenario=scenario,
        started_at__lt=attempt.started_at).exclude(pk=attempt.pk).exists()
    Evidence.objects.create(
        user=submission.user, attempt=attempt, skill=skill, family=family, level=level,
        difficulty=difficulty, scenario=scenario, seed=seed,
        objectives=attempt.objectives, mode=attempt.mode, first_outcome=outcome,
        final_outcome=outcome if final else "", hint_level=submission.hint_level,
        assistance=_assistance(submission), final_assistance=_assistance(submission) if final else "",
        independent=independent,
        delayed=bool(independent and last_success and (today - last_success.local_date).days >= DELAY_DAYS),
        transfer=bool(independent and not met_before and earlier.filter(independent=True)
                      .exclude(scenario=scenario).exists()),
        persistence=submission.persistence, active_seconds=submission.active_seconds,
        confidence=submission.confidence, verification=submission.verification,
        engine_version=submission.engine_version, local_date=today)
    _schedule(submission.user, skill, outcome, independent, today, level, submission.confidence)


def _schedule(user, skill, outcome, independent, today, level=2, confidence=None):
    """Only the first retrieval of a skill on a date moves the ladder."""
    item = ReviewItem.objects.filter(user=user, skill=skill).first()
    if item and item.last_reviewed == today:
        return
    profile = get_profile(user)
    ladder = parse_intervals(profile.review_intervals)
    step, lapses = (min(item.step, len(ladder) - 1), item.lapses) if item else (0, 0)
    confident_miss, factor = False, 1.0
    if outcome == "failed":
        step, lapses, reason = 0, lapses + bool(item), "Failed at the last attempt"
        if confidence and confidence >= CONFIDENT:
            confident_miss, reason = True, "Confident but wrong: check for a misconception"
    elif independent and confidence and confidence <= DOUBTFUL:
        reason = "Passed unaided but unsure: same interval again"
    elif independent:
        step, reason = min(step + 1, len(ladder) - 1) if item else 0, "Retention check after an unaided pass"
        factor = LEVEL_FACTOR.get(level, 1.0) if step else 1.0
    else:
        step, reason = max(step - 1, 0), "Passed with help; try it unaided"
    days = max(1, round(ladder[step] * factor * 0.85 ** lapses))
    exam = profile.exam_target_date
    if exam and exam > today:
        days = min(days, max(1, (exam - today).days // 3))
    ReviewItem.objects.update_or_create(user=user, skill=skill, defaults={
        "step": step, "lapses": lapses, "due": today + dt.timedelta(days=days), "last_reviewed": today,
        "reason": reason, "confident_miss": confident_miss})


def priority(item, today) -> tuple:
    """Most urgent first: confident mistakes, then how overdue relative to the interval."""
    interval = max(1, (item.due - item.last_reviewed).days)
    return (not item.confident_miss, -((today - item.due).days / interval), item.due, item.skill)


def advise(entry, results) -> str:
    """What to review, only as far as the observations support it."""
    by_key = {r["key"]: r for r in results}
    key = entry["key"]
    if key.startswith(("persisted", "swap-persisted")):
        if entry.get("after_observed", "").startswith("the machine stopped in emergency"):
            return ("The boot stopped. Look for a line in /etc/fstab that names something that cannot be "
                    "mounted, and test with mount -a before rebooting.")
        suffix = key.partition(":")[2]
        before = by_key.get(f"mounted:{suffix}" if suffix else "mounted") or by_key.get("swap-on")
        listed = by_key.get(f"fstab:{suffix}" if suffix else "fstab") or by_key.get("swap-fstab")
        if before and before["status"] == engine.PASS:
            if listed and listed["status"] == engine.PASS:
                return ("It worked before the reboot and /etc/fstab has a line, but the line did not bring it "
                        "back. Check the device or UUID, type and options. Do not recreate anything.")
            return ("It worked before the reboot and was lost by it. Review persistent configuration in "
                    "/etc/fstab. The file system or swap area already exists: do not recreate it.")
        return ""
    if key == "fs-size":
        size = by_key.get("lv-size")
        if size is None or size["status"] == engine.PASS:
            return ("The volume has the space; the file system on it does not use it. Grow the file system "
                    "with the tool for its type. Do not recreate it.")
        return "First get the logical volume to the required size, then check what the file system reports."
    if key.startswith("groups:"):
        return "Compare the memberships before and after. usermod -G without -a replaces the list."
    if key.startswith("data:") or key.startswith("same-"):
        return "Something that existed was lost. Review which commands destroy data before running them again."
    return ""


def _journal(submission, final, exercise):
    attempt, now = submission.attempt, timezone.now()
    failed, passed = {}, {}
    explained = engine.consequences(submission.results)
    for entry in submission.results:
        if entry["key"] in explained:
            continue
        family, level, *_ = _origin(attempt, exercise, key=entry["key"])
        key = f"{family}:{entry['concept']}"
        if entry["status"] == engine.FAIL:
            failed.setdefault(key, {**entry, "family": family, "level": level})
        elif entry["status"] == engine.PASS:
            passed.setdefault(key, entry)
    for key, entry in failed.items():
        values = {"requirement": entry["requirement"][:300], "observed": entry["observed"][:300],
                  "explanation": entry["explanation"][:400], "area": entry["area"][:80],
                  "advice": advise(entry, submission.results)[:400],
                  "skills": entry["skills"], "level": entry["level"], "last_seen": now, "clean_passes": 0}
        mistake = Mistake.objects.filter(user=submission.user, key=key).first()
        if mistake is None:
            Mistake.objects.create(user=submission.user, key=key, family=entry["family"],
                                   concept=entry["concept"], critical=entry["critical"], last_attempt=attempt,
                                   **values)
            continue
        if mistake.status not in Mistake.ACTIVE:  # it had been put right
            mistake.status, mistake.resolved_at = Mistake.Status.RECURRING, None
            mistake.corrected_at = mistake.verified_at = None
            mistake.recurrences += 1
        if mistake.last_attempt_id != attempt.pk:
            mistake.occurrences += 1
        mistake.last_attempt, mistake.critical = attempt, mistake.critical or entry["critical"]
        for name, value in values.items():
            setattr(mistake, name, value)
        mistake.save()
    if not final:
        return
    unaided = _unaided(submission, timezone.localdate())
    for mistake in Mistake.objects.filter(user=submission.user, key__in=passed.keys() - failed.keys()).exclude(
            status=Mistake.Status.RESOLVED):
        _progress_mistake(mistake, attempt, passed[mistake.key], submission.passed and unaided, now)


def _progress_mistake(mistake, attempt, entry, verified, now):
    """Open -> corrected (put right at all) -> independently verified (unaided, on another exercise)
    -> resolved (verified a second time: on a later date, or twice for a critical one)."""
    Status = Mistake.Status
    same_attempt = mistake.last_attempt_id == attempt.pk
    if mistake.status in Mistake.ACTIVE:
        mistake.status, mistake.corrected_at = Status.CORRECTED, now
        mistake.correction = f"{entry['requirement']}: {entry['observed']}"[:300]
    if verified and not same_attempt:
        mistake.clean_passes += 1
        later = mistake.verified_at and timezone.localdate(mistake.verified_at) < timezone.localdate(now)
        if mistake.status == Status.VERIFIED and (mistake.critical or later):
            mistake.status, mistake.resolved_at = Status.RESOLVED, now
        elif mistake.status != Status.VERIFIED:
            mistake.status, mistake.verified_at = Status.VERIFIED, now
        mistake.last_attempt = attempt
    mistake.save()


# --- states ------------------------------------------------------------------

def gates(rows, critical_open: bool, needs_reboot: bool = False) -> dict:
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
        # A skill about persistent configuration needs a success that was seen after a reboot.
        "G7": any(r.persistence == "persisted" for r in successes) if needs_reboot else bool(successes),
        "G8": not critical_open,
    }


def state_of(rows, critical_open: bool, due, today, needs_reboot: bool = False) -> SkillState:
    successes = [r for r in rows if r.independent]
    independent = len(successes) >= 2 and len({(r.family, r.scenario) for r in successes}) >= 2
    recent = [r for r in rows if r.hint_level == 0][-3:]
    if critical_open or sum(r.first_outcome == "failed" for r in recent) >= 2:
        return SkillState.NEEDS_REMEDIATION
    if independent and due and due <= today:
        return SkillState.REVIEW_DUE
    met = gates(rows, critical_open, needs_reboot)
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
    critical = {s for m in Mistake.objects.filter(user=user, critical=True).exclude(
        status=Mistake.Status.RESOLVED) for s in m.skills}
    due = dict(ReviewItem.objects.filter(user=user).values_list("skill", "due"))
    opened = {s for skills in Attempt.objects.filter(user=user).values_list("skills", flat=True) for s in skills}
    today = timezone.localdate()
    states = {}
    for pk, slug, needs in Skill.objects.filter(version=version).values_list("pk", "slug", "evidence"):
        if slug in rows:
            states[pk] = state_of(rows[slug], slug in critical, due.get(slug), today, "reboot" in needs)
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
        "open_mistakes": Mistake.objects.filter(user=user, status__in=Mistake.UNPROVEN).count(),
        "due_reviews": ReviewItem.objects.filter(user=user, due__lte=timezone.localdate()).count(),
    }
