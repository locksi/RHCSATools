"""What to do next, from what an exam or diagnostic verified. Nothing is inferred from work that was not done."""

from apps.academy import content

from . import exam


def build(exercise, results, confidence: dict) -> dict:
    """Weak tasks first, each with the skills that failed and the lessons that teach them."""
    tasks = exam.domains(exercise, results)
    weak = []
    for task in tasks:
        own = [r for r in results if exam.task_of(r["key"]) == task["number"]]
        failed = sorted({s for r in own if r["status"] == "fail" for s in r["skills"]})
        said = confidence.get(str(task["number"]))
        task["confidence"] = said
        task["calibration"] = ""
        if said and said >= 4 and not task["met"]:
            task["calibration"] = "Confident but not met: check for a misconception"
        elif said and said <= 2 and task["met"]:
            task["calibration"] = "Met, although you doubted it"
        if task["met"] or not failed:
            continue
        lessons = {}
        for skill in failed:
            for lesson in content.for_skill(skill):
                lessons.setdefault(lesson["id"], lesson)
        lost_at_reboot = any(r.get("after_reboot") == "fail" for r in own)
        share = task["earned"] / task["possible"] if task["possible"] else 0
        weak.append({**task, "skills": failed, "lessons": list(lessons.values())[:3], "share": share,
                     "lost_at_reboot": lost_at_reboot})  # fmt: skip
    # Confident mistakes first, then the least achieved.
    weak.sort(key=lambda t: (not t["calibration"].startswith("Confident"), t["share"], t["number"]))
    return {"tasks": tasks, "weak": weak, "reboot": any(t["lost_at_reboot"] for t in weak),
            "unmarked": [t for t in tasks if not t["possible"]]}
