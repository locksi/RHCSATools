"""What the implemented exercises can actually teach and prove, skill by skill.

Built from the exercise definitions themselves, never from a hand-written list, so
it cannot claim a scenario that does not exist. A skill's mastery is reachable
only if the existing mastery gates can all be met with the content here.
"""
from functools import lru_cache

from apps.curriculum import data
from apps.curriculum.models import Skill

from .checks import REBOOT
from .families import FAMILIES, LEVELS, generate

SCENARIOS_FOR_MASTERY = 3  # gate G2
ENVIRONMENT_EVIDENCE = {"two_hosts": "a second host", "console": "the boot console"}


@lru_cache(maxsize=1)
def catalogue() -> tuple:
    """Every scenario with the skills it can show. A skill counts only where a mandatory
    requirement worth marks is graded for it; guards alone prove nothing."""
    entries = []
    for family, module in FAMILIES.items():
        for level, names in module.SCENARIOS.items():
            for name in names:
                exercise = generate(family, level, name, 1)
                skills = frozenset(s for c in exercise.checks if c.weight and c.mandatory for s in c.skills)
                entries.append({"family": family, "level": level, "scenario": name, "skills": skills,
                                "title": exercise.title, "minutes": exercise.minutes,
                                "two_hosts": bool(exercise.others), "console": exercise.console,
                                "reboot": any(c.stage == REBOOT for c in exercise.checks)})
    return tuple(entries)


def scenarios_for(slug: str) -> list[dict]:
    return [e for e in catalogue() if slug in e["skills"]]


def _row(spec):
    found = scenarios_for(spec["id"])
    levels = sorted({e["level"] for e in found})
    evidence = spec["evidence"]
    missing = []
    if not found:
        missing.append("No graded practical exercise yet")
    else:
        if len(found) < SCENARIOS_FOR_MASTERY:
            missing.append(f"{SCENARIOS_FOR_MASTERY - len(found)} more distinct scenario type(s) for mastery")
        if "reboot" in evidence and not any(e["reboot"] for e in found):
            missing.append("A scenario verified after a reboot")
        missing += [f"An exercise with {words}" for need, words in ENVIRONMENT_EVIDENCE.items()
                    if need in evidence and not any(e[need] for e in found)]
    status = "achievable" if found and not missing else "partial" if found else "none"
    return {
        "slug": spec["id"], "title": spec["title"], "objectives": spec["objectives"],
        "kind": spec.get("kind", "official"), "area": spec.get("area", ""), "found": found,
        "scenarios": [f"{e['family']}/{e['scenario']}" for e in found],
        "levels": levels, "level_names": [LEVELS[n] for n in levels],
        "graded": len(found), "reboot_verified": sum(e["reboot"] for e in found),
        # A delayed retrieval needs one scenario (new values each time); transfer needs a second kind.
        "retention": bool(found), "transfer": len(found) >= 2,
        "achievable": status == "achievable", "status": status, "missing": missing,
    }


def build(specs) -> dict:
    """`specs` are skills as the curriculum files describe them. A professional skill maps to no
    objective, so it can never make an objective look covered."""
    rows = [_row(spec) for spec in specs]
    objectives: dict = {}
    for row in rows:
        for code in row["objectives"]:
            objectives.setdefault(code, []).append(row)
    summary = [{"code": code, "skills": len(group), "covered": sum(bool(r["graded"]) for r in group),
                "achievable": sum(r["achievable"] for r in group),
                "missing": [f"{r['title']}: {m}" for r in group for m in r["missing"]],
                "scenarios": len({s for r in group for s in r["scenarios"]})}
               for code, group in sorted(objectives.items())]
    exam = [r for r in rows if r["kind"] != "professional"]
    return {
        "rows": rows, "objectives": summary,
        "totals": {
            "skills": len(exam), "covered": sum(bool(r["graded"]) for r in exam),
            "achievable": sum(r["achievable"] for r in exam),
            "professional": len(rows) - len(exam),
            "professional_achievable": sum(r["achievable"] for r in rows if r["kind"] == "professional"),
            "objectives": len(summary), "objectives_covered": sum(bool(o["covered"]) for o in summary),
            "objectives_complete": sum(o["skills"] == o["achievable"] for o in summary),
            "scenarios": len(catalogue()),
        },
    }


def report(version) -> dict:
    """For the imported curriculum."""
    skills = Skill.objects.filter(version=version).prefetch_related("objectives").order_by("order")
    return build([{"id": s.slug, "title": s.title, "objectives": sorted(o.code for o in s.objectives.all()),
                   "evidence": s.evidence, "kind": s.kind, "area": s.area} for s in skills])


def report_from_files() -> dict:
    """For the curriculum files: needs no database."""
    return build(data.load()[1])


def markdown(data) -> str:
    t = data["totals"]
    lines = ["# Exercise coverage and mastery reachability", "",
             "Generated by `python manage.py curriculum_audit --write`. Do not edit by hand.", "",
             f"- Scenario types: {t['scenarios']}",
             f"- Exam skills with graded practical exercises: {t['covered']} of {t['skills']}",
             f"- Exam skills whose mastery is reachable: {t['achievable']} of {t['skills']}",
             f"- Skills beyond the exam whose mastery is reachable: {t['professional_achievable']} of "
             f"{t['professional']}",
             f"- Objectives with at least one practical exercise: {t['objectives_covered']} of {t['objectives']}",
             f"- Objectives where every mapped skill is reachable: {t['objectives_complete']} of {t['objectives']}",
             "", "## Implemented", "",
             "| Skill | Objectives | Scenario types | Levels | Reboot | Retention | Transfer | Mastery | Missing |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in (r for r in data["rows"] if r["graded"]):
        lines.append(
            f"| {r['title']} | {', '.join(r['objectives']) or 'beyond the exam'} | "
            f"{r['graded']}: {', '.join(r['scenarios'])} | "
            f"{', '.join(map(str, r['levels']))} | {r['reboot_verified']} | {'yes' if r['retention'] else 'no'} | "
            f"{'yes' if r['transfer'] else 'no'} | {'reachable' if r['achievable'] else 'NOT reachable'} | "
            f"{'; '.join(r['missing']) or '-'} |")
    rest = [r for r in data["rows"] if not r["graded"]]
    if rest:
        lines += ["", "## No practical exercise", "", "| Skill | Objectives | Missing |", "|---|---|---|"]
        lines += [f"| {r['title']} | {', '.join(r['objectives']) or 'beyond the exam'} | "
                  f"{'; '.join(r['missing'])} |" for r in rest]
    return "\n".join(lines) + "\n"
