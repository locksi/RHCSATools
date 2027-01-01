"""Read, validate and render the curriculum files. No Django imports."""
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent


KINDS = ("official", "supporting", "professional")
ENVIRONMENTS = {"single": "one machine", "storage": "one machine with empty disks",
                "pair": "a server and a second host", "console": "the boot menu or the console"}


def versions(directory=ROOT / "curriculum"):
    """One directory per version, oldest first. The last one is current."""
    return sorted(p for p in directory.iterdir() if (p / "objectives.yaml").exists())


def load(directory=None):
    directory = directory or versions()[-1]
    curriculum = yaml.safe_load((directory / "objectives.yaml").read_text(encoding="utf-8"))
    skills = yaml.safe_load((directory / "skills.yaml").read_text(encoding="utf-8"))["skills"]
    return curriculum, skills


def validate(curriculum, skills):
    """Return a list of problems; empty means the data is consistent."""
    errors = []
    objective_ids = [o["id"] for c in curriculum["categories"] for o in c["objectives"]]
    categories = {c["code"] for c in curriculum["categories"]}
    skill_ids = [s["id"] for s in skills]
    for label, ids in (("objective", objective_ids), ("skill", skill_ids)):
        errors += [f"duplicate {label} id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for skill in skills:
        kind = skill.get("kind", "official")
        if kind not in KINDS:
            errors.append(f"{skill['id']}: unknown kind {kind}")
        if not skill["objectives"] and (kind != "professional" or skill.get("area") not in categories):
            errors.append(f"{skill['id']}: maps to no objective")
        if skill["objectives"] and kind == "professional":
            errors.append(f"{skill['id']}: a professional skill must not count towards an objective")
        errors += [f"{skill['id']}: unknown objective {o}" for o in skill["objectives"] if o not in objective_ids]
        errors += [f"{skill['id']}: unknown prerequisite {r}" for r in skill["requires"] if r not in skill_ids]
    covered = {o for s in skills if s.get("kind", "official") == "official" for o in s["objectives"]}
    errors += [f"objective {o} has no skill" for o in objective_ids if o not in covered]
    errors += [f"objective {o['id']}: unknown environment {o['env']}" for c in curriculum["categories"]
               for o in c["objectives"] if o.get("env", "single") not in ENVIRONMENTS]
    try:
        tuple(TopologicalSorter({s["id"]: s["requires"] for s in skills}).static_order())
    except CycleError as exc:
        errors.append("prerequisite cycle: " + " -> ".join(exc.args[1]))
    return errors


def depth_by_skill(skills):
    requires = {s["id"]: s["requires"] for s in skills}
    depth = {}
    for skill_id in TopologicalSorter(requires).static_order():
        depth[skill_id] = 1 + max((depth[r] for r in requires[skill_id]), default=0)
    return depth
