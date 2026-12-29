"""What the learner is shown about their submissions, by learning mode."""
from apps.exercises.models import Attempt

from . import engine
from .models import Submission
from .services import CHECKPOINT, refusal

LABELS = {engine.PASS: ("Pass", "ok"), engine.FAIL: ("Fail", "bad"), engine.NOT_RUN: ("Not run", "info"),
          engine.ERROR: ("Error", "warn"), engine.UNVERIFIABLE: ("Unverifiable", "info")}


def _row(entry):
    label, tone = LABELS[entry["status"]]
    after = LABELS.get(entry["after_reboot"]) if entry["after_reboot"] else None
    return {**entry, "label": label, "tone": tone,
            "after_label": after[0] if after else "", "after_tone": after[1] if after else "",
            "marks": entry["weight"] if entry["status"] == engine.PASS else 0}


def compare(earlier, later):
    """Requirement by requirement, what changed between two sets of results."""
    before = {e["key"]: e for e in (earlier or [])}
    rows = []
    for entry in later:
        old = before.get(entry["key"])
        if old is None:
            continue
        was, now = old["status"], entry["status"]
        change = ("fixed" if was == engine.FAIL and now == engine.PASS
                  else "now failing" if was == engine.PASS and now == engine.FAIL
                  else "still failing" if was == now == engine.FAIL else "")
        rows.append({"requirement": entry["requirement"], "before": LABELS[was], "after": LABELS[now],
                     "change": change})
    return rows


def _skills(results):
    totals: dict = {}
    for entry in results:
        if entry["status"] not in (engine.PASS, engine.FAIL):
            continue
        for skill in entry["skills"]:
            row = totals.setdefault(skill, {"skill": skill, "met": 0, "total": 0})
            row["total"] += 1
            row["met"] += entry["status"] == engine.PASS
    return sorted(totals.values(), key=lambda r: r["skill"])


def panel(attempt, selected=None, failed_only=False) -> dict:
    submissions = list(attempt.submissions.all())  # newest first
    active = next((s for s in submissions if s.is_active), None)
    done = [s for s in submissions if not s.is_active]
    shown = next((s for s in done if str(s.number) == str(selected)), done[0] if done else None)
    previous = None
    if shown:
        previous = next((s for s in done if s.number < shown.number and s.results), None)
    rows = [_row(e) for e in shown.results] if shown else []
    failed = [r for r in rows if r["status"] == engine.FAIL]
    lab = attempt.lab
    guided = attempt.mode == Attempt.Mode.GUIDED
    exam = attempt.mode == Attempt.Mode.EXAM
    return {
        "grading_active": active, "submission": shown, "history": submissions,
        "rows": failed if failed_only else rows, "failed_count": len(failed), "failed_only": failed_only,
        "explain": bool(shown) and (guided or (exam and shown.kind == Submission.Kind.FINAL) or shown.explained),
        "can_ask_explain": bool(shown) and not guided and not exam and not shown.explained and bool(failed),
        "guided_help": guided, "exam": exam,
        "comparison": [c for c in compare(previous.results, shown.results) if c["change"]] if previous else [],
        "previous": previous, "skill_rows": _skills(shown.results) if shown else [],
        "check_refusal": refusal(attempt, Submission.Kind.CHECK),
        "submit_refusal": refusal(attempt, Submission.Kind.FINAL),
        "can_recover": bool(lab) and attempt.is_open and not active
                       and lab.machines.filter(snapshots__name=CHECKPOINT).exists(),
        "Persistence": Submission.Persistence,
    }
