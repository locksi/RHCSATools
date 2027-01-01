"""Numbers for the dashboard. Each says what it counts; none stands in for another."""
import datetime as dt

from apps.core.states import SkillState
from apps.curriculum.models import ExaminationObjective, Skill
from apps.curriculum.services import active_version
from apps.exercises import coverage
from apps.grading import evidence
from apps.grading.models import Evidence, Mistake, Submission

CONFIDENCE = {1: "Guessing", 2: "Unsure", 3: "Somewhat", 4: "Confident", 5: "Very confident"}
BAR = 220  # width of a full bar in the SVG charts
STATE_ORDER = (SkillState.NEEDS_REMEDIATION, SkillState.REVIEW_DUE, SkillState.LEARNING, SkillState.INTRODUCED,
               SkillState.PRACTISING)


def _first_rated(user):
    """The first graded submission of each attempt that carries a confidence rating."""
    seen = {}
    for s in Submission.objects.filter(user=user, status="graded", confidence__isnull=False).order_by(
            "attempt_id", "number"):
        seen.setdefault(s.attempt_id, s)
    return list(seen.values())


def calibration(user) -> dict:
    """Confidence against what the grader saw. Used to prioritise review, never to award anything."""
    rows = []
    rated = [(s.confidence, not any(r["status"] == "fail" for r in s.results), s) for s in _first_rated(user)]
    for level, label in CONFIDENCE.items():
        group = [correct for confidence, correct, _ in rated if confidence == level]
        share = round(100 * sum(group) / len(group)) if group else None
        rows.append({"level": level, "label": label, "total": len(group), "correct": sum(group), "percent": share,
                     "width": round(BAR * (share or 0) / 100), "expected": round(BAR * (level - 0.5) / 5)})
    misses = [s for confidence, correct, s in rated if confidence >= 4 and not correct]
    doubts = sum(confidence <= 2 and correct for confidence, correct, _ in rated)
    passes = [e for e in Evidence.objects.filter(user=user, final_outcome="passed").order_by("-created_at")[:20]]
    assisted = sum(not e.independent for e in passes)
    findings = []
    if misses:
        findings.append(f"Confident but wrong {len(misses)} time(s): possible misconceptions. "
                        "These are reviewed first.")
    if doubts:
        findings.append(f"Right despite doubt {doubts} time(s): you know more than you feel.")
    consistent = sum((confidence >= 4 and correct) or (confidence <= 2 and not correct)
                     for confidence, correct, _ in rated)
    if consistent:
        findings.append(f"Confidence matched the result {consistent} time(s).")
    if len(passes) >= 5 and assisted / len(passes) > 0.5:
        findings.append(f"{assisted} of your last {len(passes)} skill passes used help. Try some unaided.")
    return {"rows": rows, "total": len(rated), "findings": findings, "bar": BAR}


def _ratio(successes, total):
    return {"successes": successes, "total": total,
            "percent": round(100 * successes / total) if total else None}


def retention_and_transfer(user) -> dict:
    """Retention: first answers 7 or more days after the previous success of that skill.
    Transfer: first answers on a kind of problem not met before, after an earlier independent success."""
    by_skill: dict = {}
    for row in Evidence.objects.filter(user=user).order_by("created_at", "id"):
        by_skill.setdefault(row.skill, []).append(row)
    delayed, transfer = [], []
    for rows in by_skill.values():
        last_success, shown, met = None, False, set()
        for row in rows:
            kind = (row.family, row.scenario)
            if last_success and (row.local_date - last_success) >= dt.timedelta(days=evidence.DELAY_DAYS):
                delayed.append(row.first_outcome == "passed" and row.hint_level == 0)
            if shown and kind not in met:
                transfer.append(row.independent)
            met.add(kind)
            if "passed" in (row.first_outcome, row.final_outcome):
                last_success = row.local_date
            shown = shown or row.independent
    return {"retention": _ratio(sum(delayed), len(delayed)), "transfer": _ratio(sum(transfer), len(transfer))}


def funnel(user) -> list[tuple[str, int, int]]:
    """Objectives at each stage, against all of them. Incomplete content is visible here."""
    version = active_version()
    objectives = list(ExaminationObjective.objects.filter(category__version=version).prefetch_related("skills"))
    rows = list(Evidence.objects.filter(user=user))
    attempted = {r.skill for r in rows}
    independent = {r.skill for r in rows if r.independent}
    states = evidence.skill_states(user, version)
    mastered = {s.slug for s in Skill.objects.filter(version=version) if states[s.pk] == SkillState.MASTERED}
    covered = {s for e in coverage.catalogue() for s in e["skills"]}
    total = len(objectives)
    slugs = [{s.slug for s in o.skills.all()} for o in objectives]
    return [("In the curriculum", total, total),
            ("With a practical exercise", sum(bool(s & covered) for s in slugs), total),
            ("Attempted", sum(bool(s & attempted) for s in slugs), total),
            ("Independently demonstrated", sum(bool(s & independent) for s in slugs), total),
            ("Mastered (every skill)", sum(bool(s) and s <= mastered for s in slugs), total)]


def heatmap(user) -> list[dict]:
    """Every skill with an exercise, grouped by the part of its name before the dot."""
    version = active_version()
    states = evidence.skill_states(user, version)
    groups: dict = {}
    for skill in Skill.objects.filter(version=version).order_by("order"):
        if coverage.scenarios_for(skill.slug):
            state = states[skill.pk]
            groups.setdefault(skill.slug.split(".")[0], []).append(
                {"skill": skill, "state": state, "label": SkillState(state).label,
                 "short": skill.slug.split(".")[1]})
    return [{"name": name, "cells": cells} for name, cells in groups.items()]


def weakest(user, limit=4) -> list[dict]:
    cells = [c for group in heatmap(user) for c in group["cells"] if c["state"] in STATE_ORDER]
    cells.sort(key=lambda c: (STATE_ORDER.index(c["state"]), c["skill"].order))
    return cells[:limit]


def recurring(user, limit=4):
    found = Mistake.objects.filter(user=user, status__in=Mistake.UNPROVEN)
    return sorted(found, key=lambda m: (-(m.recurrences * 10 + m.occurrences), m.key))[:limit]
