"""Today's session: what to do, how long it takes and why.

Deterministic for a given history, date and settings. Nothing is stored: each visit
builds the plan from current state, so finishing something replans automatically, a
missed day leaves no backlog of plans, and an overdue review stays listed until it is
actually reviewed.
"""
import datetime as dt
from statistics import median

from django.urls import reverse
from django.utils import timezone

from apps.accounts.services import get_profile, session_blocks
from apps.core.states import SkillState
from apps.curriculum.models import Skill
from apps.curriculum.services import active_version
from apps.exercises import coverage, recall, study
from apps.exercises.families import FAMILIES
from apps.exercises.models import Attempt
from apps.exercises.services import open_attempt
from apps.grading import evidence
from apps.grading.models import Evidence, Mistake, ReviewItem

DEFAULT_MINUTES = {1: 15, 2: 20, 3: 30}  # until the learner's own times are known
SETUP_MINUTES = 3
PRESETS = (15, 30, 45, 60, 90)
PRIORITIES = {
    "review": "Overdue retention review", "critical": "Recurring critical mistake", "mistake": "Open mistake",
    "weak": "Weak skill", "assisted": "Previously passed with help", "transfer": "Transfer to a new problem",
    "new": "New curriculum", "maintenance": "Maintenance practice",
}
ORDER = list(PRIORITIES)


class _History:
    def __init__(self, user, today):
        self.user, self.today = user, today
        version = active_version()
        self.skills = list(Skill.objects.filter(version=version).order_by("depth", "order")) if version else []
        self.titles = {s.slug: s.title for s in self.skills}
        self.states = evidence.skill_states(user, version) if version else {}
        self.state = {s.slug: self.states[s.pk] for s in self.skills}
        self.rows = list(Evidence.objects.filter(user=user))
        attempts = list(Attempt.objects.filter(user=user).exclude(family="").values(
            "family", "level", "scenario", "started_at", "active_seconds"))
        self.tried: dict = {}
        times: dict = {}
        for a in attempts:
            key = (a["family"], a["scenario"])
            self.tried[key] = max(self.tried.get(key, a["started_at"]), a["started_at"])
            if a["active_seconds"] >= 60:
                times.setdefault((a["family"], a["level"]), []).append(a["active_seconds"])
        self.times = {k: median(v) / 60 for k, v in times.items()}

    def minutes(self, family, level) -> int:
        return round(self.times.get((family, level), DEFAULT_MINUTES[level]) + SETUP_MINUTES)

    def choose(self, wanted: set, family="", level=0, unseen_only=False):
        """The scenario that covers most of these skills, preferring the one met longest ago,
        then the easier level. Avoids repeating what was just done."""
        options = [e for e in coverage.catalogue() if e["skills"] & wanted
                   and (not family or e["family"] == family) and (not level or e["level"] == level)
                   and not (unseen_only and (e["family"], e["scenario"]) in self.tried)]
        never = dt.datetime.min.replace(tzinfo=dt.UTC)
        return min(options, key=lambda e: (self.tried.get((e["family"], e["scenario"]), never),
                                           -len(e["skills"] & wanted), e["level"], e["family"], e["scenario"]),
                   default=None)


def _item(history, kind, entry, skills, reason):
    family, level = entry["family"], entry["level"]
    return {"kind": kind, "priority": PRIORITIES[kind], "reason": reason, "skills": sorted(skills),
            "skill_titles": [history.titles.get(s, s) for s in sorted(skills)],
            # Named by what it practises, not by the scenario: a scenario name can give the fault away.
            "title": f"{FAMILIES[family].TITLE}: {history.titles.get(min(skills), min(skills))}",
            "family": family, "level": level, "scenario": entry["scenario"],
            "minutes": history.minutes(family, level)}


def candidates(history) -> list[dict]:
    """Everything worth doing, most important first. One exercise may serve several skills."""
    today, items, taken = history.today, [], set()

    def add(kind, wanted, reason, family="", level=0, unseen_only=False):
        wanted = set(wanted) - taken
        if not wanted:
            return
        entry = history.choose(wanted, family, level, unseen_only) or (
            level and history.choose(wanted, family, 0, unseen_only))
        if not entry:
            return
        served = entry["skills"] & wanted
        taken.update(served)
        items.append(_item(history, kind, entry, served, reason))

    due = sorted(ReviewItem.objects.filter(user=history.user, due__lte=today),
                 key=lambda item: evidence.priority(item, today))
    for item in due:
        late = (today - item.due).days
        note = "confident but wrong last time" if item.confident_miss else item.reason.lower()
        add("review", [item.skill], f"Due {'today' if not late else f'{late} day(s) ago'}: {note}.")
    mistakes = list(Mistake.objects.filter(user=history.user, status__in=Mistake.UNPROVEN))
    mistakes.sort(key=lambda m: (not m.critical, -(m.recurrences + m.occurrences), m.key))
    for m in mistakes:
        kind = "critical" if m.critical else "mistake"
        seen = f"seen in {m.occurrences} attempt(s)" + (f", came back {m.recurrences}×" if m.recurrences else "")
        add(kind, m.skills, f"{m.concept.capitalize()}: {m.get_status_display().lower()}, {seen}.",
            m.family, m.level)
    for slug, state in history.state.items():
        if state == SkillState.NEEDS_REMEDIATION:
            add("weak", [slug], "Recent unaided attempts failed.")
    rows = history.rows
    independent = {r.skill for r in rows if r.independent}
    for slug in sorted({r.skill for r in rows if r.final_outcome == "passed"} - independent):
        add("assisted", [slug], "Passed only with help so far; try it unaided.")
    for slug in sorted(independent - {r.skill for r in rows if r.transfer}):
        add("transfer", [slug], "Shown once unaided; now on a kind of problem you have not met.",
            unseen_only=True)
    assessed = {r.skill for r in rows}
    for skill in history.skills:
        if skill.slug not in assessed and coverage.scenarios_for(skill.slug):
            add("new", [skill.slug], "Next skill in prerequisite order with a practical exercise.")
    for slug, state in history.state.items():
        if state in (SkillState.INDEPENDENT, SkillState.AWAITING_RETENTION, SkillState.MASTERED):
            add("maintenance", [slug], "Keeps a demonstrated skill in use.")
    return items


def working_minutes(profile, minutes: int) -> int:
    """Session length less its breaks: what exercises can actually fill."""
    blocks = session_blocks(minutes, profile.focus_block_minutes, profile.break_minutes)
    return sum(length for kind, length in blocks if kind != "break")


def session_plan(user, minutes: int) -> dict:
    """The plan for a session of this length, breaks included. Dashboard and Today both use this."""
    return plan(user, working_minutes(get_profile(user), minutes))


def plan(user, minutes: int, today=None) -> dict:
    """Fit the candidates into `minutes`. Reviews are capped so that new material is never
    squeezed out; new material gets room so that it is never the only thing either."""
    today = today or timezone.localdate()
    profile = get_profile(user)
    history = _History(user, today)
    found = candidates(history)
    reviews = [i for i in found if i["kind"] == "review"]
    share = profile.max_review_share / 100
    if sum(i["minutes"] for i in reviews) > 2 * share * minutes:
        share = max(share, 0.5)  # a backlog gets more of the session, never all of it
    has_new = any(i["kind"] == "new" for i in found)
    reserve = 0
    if has_new and minutes >= 45:
        reserve = min(i["minutes"] for i in found if i["kind"] == "new")

    chosen, spent, review_spent = [], 0, 0
    resume = open_attempt(user)
    if resume:
        chosen.append({"kind": "resume", "priority": "Resume", "title": resume.title, "reason":
                       "You left this exercise open. Finish it before starting another.",
                       "minutes": max(5, history.minutes(resume.family, resume.level) - resume.active_seconds // 60)
                       if resume.family else 15, "url": reverse("exercises:workspace", args=[resume.pk]),
                       "skills": [], "skill_titles": []})
        spent = chosen[0]["minutes"]
    deferred = []
    for item in found:
        limit = minutes - (reserve if item["kind"] != "new" and not any(c["kind"] == "new" for c in chosen) else 0)
        over_share = item["kind"] == "review" and review_spent and review_spent + item["minutes"] > share * minutes
        if spent + item["minutes"] <= limit and not over_share:
            chosen.append(item)
            spent += item["minutes"]
            review_spent += item["minutes"] if item["kind"] == "review" else 0
        else:
            deferred.append(item)
    # Fill what is left with recall questions, which need no lab.
    due_skills = {s for i in reviews for s in i["skills"]}
    questions = recall.pick(user, due_skills, limit=max(0, (minutes - spent) // recall.MINUTES))
    if questions:
        length = len(questions) * recall.MINUTES
        chosen.append({"kind": "recall", "priority": "Active recall", "title": f"{len(questions)} recall questions",
                       "reason": "Answer from memory first, then compare. Practice only: it moves no grade.",
                       "minutes": length, "url": reverse("grading:reviews") + "#recall",
                       "skills": [], "skill_titles": []})
        spent += length

    week_start = today - dt.timedelta(days=today.weekday())
    done_week = study.seconds_between(user, week_start, today) / 3600
    last = user.attempts.order_by("-started_at").first()
    away = (today - timezone.localdate(last.started_at)).days if last else None
    overdue_left = [i for i in deferred if i["kind"] == "review"]
    return {
        "minutes": minutes, "items": chosen, "planned": spent,
        "deferred": overdue_left, "overdue_count": ReviewItem.objects.filter(user=user, due__lt=today).count(),
        "due_count": ReviewItem.objects.filter(user=user, due__lte=today).count(),
        "away_days": away if away and away > 2 else None,
        "week_done": round(done_week, 1), "week_target": profile.weekly_target_hours,
        "week_left": round(max(0, profile.weekly_target_hours - done_week), 1),
        "next": next((i for i in chosen if "family" in i), found[0] if found else None),
    }
