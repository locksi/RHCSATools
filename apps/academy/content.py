"""The course and the command reference: original text kept in academy/*.yaml.

A lesson that misses one of its required parts, or points at an exercise, command or skill that does
not exist, is an error that the tests and `curriculum_audit` report.
"""
import re
from functools import lru_cache
from pathlib import Path

import yaml

from apps.curriculum import data

ROOT = Path(__file__).resolve().parents[2] / "academy"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,39}\Z")
PAGE = re.compile(r"[A-Za-z0-9._@:-]+\([1-9][a-z]?\)\Z")
#: Everything a lesson must have, in the order it is shown.
LESSON = ("id", "title", "minutes", "skills", "goals", "requires", "explain", "why", "scene", "commands", "files",
          "syntax", "examples", "mistakes", "trouble", "verify", "undo", "docs", "recall", "explain_it", "points",
          "practice", "advanced")
OPTIONAL = {"visual"}
PAIRS = ("files", "mistakes", "trouble", "verify", "undo", "docs", "recall")
MAY_BE_EMPTY = {"requires", "files"}
PRACTICE = ("guided", "solo", "transfer")
VISUALS = {"flow": ("steps",), "pipeline": ("files", "command"), "mode": ("mode", "name"), "umask": ("value",),
           "cron": ("value",), "prefix": ("value", "other"), "storage": (), "selinux": ()}
COMMAND = ("name", "topic", "summary", "purpose", "syntax", "args", "flags", "examples", "breakdown", "errors",
           "related", "man", "verify", "undo", "danger", "skills", "drills")
DANGER = {"none": "", "changes": "Changes the system", "destructive": "Can destroy data"}
DRILLS = {"recall": "Recall the command", "missing": "Supply what is missing", "fix": "Correct the command",
          "output": "Read the output", "compare": "Compare commands", "docs": "Find it in the documentation"}


def _load(directory):
    return [yaml.safe_load(path.read_text(encoding="utf-8")) for path in sorted((ROOT / directory).glob("*.yaml"))]


@lru_cache(maxsize=1)
def modules() -> tuple:
    """Modules in the recommended order, each with its lessons."""
    found = []
    for number, module in enumerate(_load("modules"), 1):
        lessons = []
        for position, lesson in enumerate(module["lessons"], 1):
            lessons.append({**lesson, "module": module["id"], "module_title": module["title"],
                            "number": f"{number}.{position}"})
        found.append({**module, "number": number, "lessons": lessons, "minutes": sum(x["minutes"] for x in lessons)})
    return tuple(found)


@lru_cache(maxsize=1)
def lessons() -> dict:
    return {lesson["id"]: lesson for module in modules() for lesson in module["lessons"]}


@lru_cache(maxsize=1)
def commands() -> dict:
    return {item["name"]: item for topic in _load("commands") for item in topic}


@lru_cache(maxsize=1)
def drills() -> dict:
    """{key: drill}; a key names its command and its position there."""
    return {f"{name}:{n}": {**drill, "key": f"{name}:{n}", "command": name}
            for name, item in commands().items() for n, drill in enumerate(item["drills"], 1)}


def recall_cards() -> list:
    """Every lesson question in the shape the recall deck uses."""
    return [(f"{lesson['id']}:{n}", "concept", tuple(lesson["skills"]), question, answer)
            for lesson in lessons().values() for n, (question, answer) in enumerate(lesson["recall"], 1)]


def for_skill(slug) -> list[dict]:
    return [lesson for lesson in lessons().values() if slug in lesson["skills"]]


def search(query: str, limit=30) -> dict:
    """Every word has to occur; a hit in a title counts more than one in the text."""
    words = [w for w in query.lower().split() if w][:6]
    if not words:
        return {"lessons": [], "commands": []}

    def rank(fields):
        score = 0
        for word in words:
            best = max((weight for weight, text in fields if word in text.lower()), default=0)
            if not best:
                return 0
            score += best
        return score

    def best(items):
        return [item for score, _, item in sorted(items, key=lambda x: (-x[0], x[1])) if score][:limit]

    return {
        "lessons": best((rank(((8, x["title"]), (5, " ".join(x["commands"])), (4, " ".join(x["goals"])),
                               (3, " ".join(p for p, _ in x["files"])), (1, x["explain"] + x["why"] + x["advanced"]))),
                         x["number"].zfill(6), x) for x in lessons().values()),
        "commands": best((rank(((8, x["name"]), (4, x["summary"]), (2, x["topic"]),
                                (1, x["purpose"] + " ".join(f"{a} {b}" for a, b in x["flags"])))), x["name"], x)
                         for x in commands().values())}


# --- validation --------------------------------------------------------------

def _pairs(value):
    return isinstance(value, list) and all(isinstance(r, list) and len(r) == 2
                                           and all(isinstance(t, str) and t.strip() for t in r) for r in value)


def _breakdown(value):
    """Every part has to appear in the command, in order, so the picture cannot drift from the text."""
    if not isinstance(value, dict) or set(value) != {"command", "parts"}:
        return False
    at = 0
    for part in value["parts"]:
        token = part[0] if isinstance(part, list) and len(part) == 3 and all(isinstance(t, str) for t in part) else ""
        at = value["command"].find(token, at) if token else -1
        if at < 0:
            return False
        at += len(token)
    return len(value["parts"]) >= 2


def validate() -> list[str]:
    from apps.exercises.families import FAMILIES

    skills = {s["id"] for s in data.load()[1]}
    scenarios = {f"{family}/{name}" for family, module in FAMILIES.items()
                 for names in module.SCENARIOS.values() for name in names}
    known, wanted, errors = commands(), lessons(), []
    seen = [lesson["id"] for module in modules() for lesson in module["lessons"]]
    errors += [f"lesson {x}: used twice" for x in sorted({x for x in seen if seen.count(x) > 1})]
    for lesson in wanted.values():
        extra = set(lesson) - set(LESSON) - OPTIONAL - {"module", "module_title", "number"}
        missing = [k for k in LESSON if k not in lesson or (not lesson[k] and k not in MAY_BE_EMPTY)]
        problems = [f"missing {k}" for k in missing] + [f"unknown field {k}" for k in sorted(extra)]
        if missing:
            errors += [f"lesson {lesson['id']}: {p}" for p in problems]
            continue
        problems += [f"{k} must be pairs of text" for k in PAIRS if not _pairs(lesson[k])]
        problems += [f"unknown skill {s}" for s in lesson["skills"] if s not in skills]
        problems += [f"unknown command {c}" for c in lesson["commands"] if c not in known]
        problems += [f"unknown prerequisite {r}" for r in lesson["requires"] if r not in wanted]
        problems += [f"comes after its own prerequisite {r}" for r in lesson["requires"]
                     if r in seen and seen.index(r) >= seen.index(lesson["id"])]
        problems += [f"not a manual page: {page}" for page, _ in lesson["docs"] if not PAGE.match(page)
                     and not page.startswith("/usr/share/doc/")]
        if not SLUG.match(lesson["id"]):
            problems.append("invalid id")
        if not isinstance(lesson["minutes"], int) or not 5 <= lesson["minutes"] <= 60:
            problems.append("minutes must be 5 to 60")
        if not _breakdown(lesson["syntax"]):
            problems.append("the syntax breakdown does not match its command")
        if not all(isinstance(e, dict) and set(e) == {"say", "run", "output", "read"} for e in lesson["examples"]):
            problems.append("an example needs say, run, output and read")
        if set(lesson["practice"]) != set(PRACTICE) or not set(lesson["practice"].values()) <= scenarios:
            problems.append("practice needs three existing scenarios: guided, solo and transfer")
        elif len(set(lesson["practice"].values())) < 3:
            problems.append("the three practice scenarios must differ")
        visual = lesson.get("visual")
        if visual and (visual["kind"] not in VISUALS or not {"title", *VISUALS[visual["kind"]]} <= set(visual)):
            problems.append("unknown or incomplete visual")
        errors += [f"lesson {lesson['id']}: {p}" for p in problems]
    for command in known.values():
        problems = [f"missing {k}" for k in COMMAND if k not in command]
        if problems:
            errors += [f"command {command.get('name')}: {p}" for p in problems]
            continue
        problems += [f"unknown field {k}" for k in sorted(set(command) - set(COMMAND))]
        problems += [f"unknown related command {r}" for r in command["related"] if r not in known]
        problems += [f"unknown skill {s}" for s in command["skills"] if s not in skills]
        problems += [f"not a manual page: {m}" for m in command["man"] if not PAGE.match(m)]
        problems += [] if _pairs(command["flags"]) and _pairs(command["errors"]) else ["flags and errors are pairs"]
        problems += [] if command["danger"] in DANGER else ["unknown danger level"]
        problems += [] if _breakdown(command["breakdown"]) else ["the breakdown does not match its command"]
        problems += [] if all(a[1] in ("required", "optional") for a in command["args"]) else ["args need a kind"]
        for drill in command["drills"]:
            if drill.get("kind") not in DRILLS or not drill.get("ask") or not drill.get("why"):
                problems.append("a drill needs kind, ask and why")
            elif ("options" in drill) == ("accept" in drill) or (
                    "options" in drill and drill.get("answer") not in range(len(drill["options"]))):
                problems.append("a drill has either options with an answer, or accepted commands")
        errors += [f"command {command['name']}: {p}" for p in problems]
    return errors
