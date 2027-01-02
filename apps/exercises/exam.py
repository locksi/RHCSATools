"""A practice examination: several tasks on one machine, graded together after one restart.

A mock exam is a composite exercise built from its seed, so the ordinary grading pipeline marks it. The tasks,
the marking and the pass mark are this application's own. They are not Red Hat's, and a good score here does not
predict the result of the certification exam."""

import random
from dataclasses import replace

from labd.errors import LabdError
from labd.guest import probe as valid_probe
from labd.guest import setup_script

from .families import FAMILIES, generate
from .families.base import Exercise

FAMILY = "mock"
PASS_PERCENT = 70  # internal threshold
# level: (title, minutes, task slots). A slot lists the areas that may fill it; each area is used once at most.
SIZES = {
    1: ("Short practice exam", 60, (("tools", "scripting"), ("accounts", "permissions"),
                                    ("lvm", "filesystems"), ("network", "security", "running"))),  # fmt: skip
    2: ("Full practice exam", 150, (("tools",), ("scripting",), ("accounts",), ("permissions",),
                                    ("lvm", "filesystems"), ("running",), ("security",), ("network",),
                                    ("software",))),  # fmt: skip
    3: ("Diagnostic", 90, (("tools",), ("scripting",), ("accounts",), ("permissions",), ("lvm", "filesystems"),
                           ("running",), ("security",), ("network",), ("software",))),  # fmt: skip
}
DIAGNOSTIC = 3
# Tasks that change how the whole machine behaves, or need the learner to leave it in an unusual state.
EXCLUDED = {("security", "permissive"), ("remote", "nfs-mount")}


def _survives_restart(part) -> bool:
    """The exam restarts the machine, so a task about a running process could never be met."""
    return not any(query[0] == "proc" for check in part.checks for query in check.needs.get("queries", ()))


def _merge(left: dict, right: dict) -> dict:
    """Combine two descriptions; lists are joined and differing single values are a conflict."""
    merged = dict(left)
    for key, value in right.items():
        if key not in merged:
            merged[key] = value
        elif isinstance(value, list) and isinstance(merged[key], list):
            merged[key] = merged[key] + [item for item in value if item not in merged[key] or key == "steps"]
        elif isinstance(value, dict) and isinstance(merged[key], dict):
            merged[key] = _merge(merged[key], value)
        elif merged[key] != value:
            raise ValueError(f"conflicting {key}")
    return merged


def _prefixed(check, number):
    prefix = f"t{number}."
    return replace(check, key=prefix + check.key, follows=tuple(prefix + key for key in check.follows),
                   requirement=f"Task {number}: {check.requirement}")  # fmt: skip


def _fits(parts) -> tuple | None:
    """The merged setup and checks, if one machine can hold all of these tasks."""
    setup, checks = {}, []
    try:
        for number, part in enumerate(parts, 1):
            setup = _merge(setup, part.setup)
            checks += [_prefixed(check, number) for check in part.checks]
        setup = _merge(setup, {"requires": sorted({c for p in parts for c in p.requires})})
        setup_script(setup, ["disk1", "disk2"])
        from .checks import probe_for

        valid_probe(probe_for(checks))
    except (LabdError, ValueError):
        return None
    return setup, checks


def compose(level: int, seed: int) -> Exercise:
    title, minutes, slots = SIZES[level]
    rng = random.Random(f"{FAMILY}/{level}/{seed}")
    parts: list[Exercise] = []
    used: set[str] = set()
    for slot in slots:
        areas = [a for a in slot if a not in used and a in FAMILIES]
        options = [(area, lvl, name) for area in areas for lvl, names in FAMILIES[area].SCENARIOS.items()
                   for name in names if (area, name) not in EXCLUDED]  # fmt: skip
        rng.shuffle(options)
        # Mostly intermediate, some challenging: the order of the options is the seed's, the preference is ours.
        wanted = rng.choice((1, 1, 2) if level == DIAGNOSTIC else (2, 2, 2, 3, 1))
        options.sort(key=lambda option: abs(option[1] - wanted))
        for area, lvl, name in options:
            part = generate(area, lvl, name, rng.randrange(2**31))
            if not part.console and not part.others and _survives_restart(part) and _fits([*parts, part]):
                parts.append(part)
                used.add(area)
                break
    setup, checks = _fits(parts)
    requirements = tuple(f"Task {n}: {line}" for n, part in enumerate(parts, 1) for line in part.requirements)
    reference = tuple(line for part in parts for line in part.reference)
    return Exercise(
        family=FAMILY, level=level, scenario_key=FAMILY, seed=seed, title=title,
        scenario=f"{len(parts)} tasks on one server. Everything must still work after a restart. "
        "Only the system's own documentation is available.",
        requirements=requirements,
        constraints=("One submission.", "Keep SELinux enforcing and the firewall running unless a task says otherwise."),  # noqa: E501
        difficulty="Examination practice", minutes=minutes,
        learning=("Working independently against the clock",),
        skills=tuple(sorted({s for part in parts for s in part.skills})),
        prediction="", hints=(), concept="", prompts=(), template="storage",
        requires=tuple(sorted({c for p in parts for c in p.requires})),
        packages=tuple(sorted({c for p in parts for c in p.packages})),
        setup=setup, reference=reference, checks=tuple(checks), parts=tuple(parts),
    )  # fmt: skip


def task_of(key: str) -> int:
    """The task number a result key belongs to; 0 outside an exam."""
    head = key.partition(".")[0]
    return int(head[1:]) if head.startswith("t") and head[1:].isdigit() else 0


def domains(exercise: Exercise, results) -> list[dict]:
    """Marks per task, with the area it came from."""
    table = []
    for number, part in enumerate(exercise.parts, 1):
        own = [r for r in results if task_of(r["key"]) == number]
        table.append({
            "number": number, "area": FAMILIES[part.family].TITLE, "title": part.title,
            "family": part.family, "level": part.level,
            "earned": sum(r["weight"] for r in own if r["status"] == "pass"),
            "possible": sum(r["weight"] for r in own if r["status"] in ("pass", "fail")),
            "met": bool(own) and all(r["status"] == "pass" for r in own if r["mandatory"] or r["critical"]),
        })  # fmt: skip
    return table
