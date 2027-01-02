"""What the visualizer tab shows. Observed facts are labelled as observed, everything else as what it is."""
from apps.grading import observe, visual
from apps.grading.models import Observation

from . import dac, overview
from .models import Attempt

STATES = (("initial", "As prepared"), ("current", "Latest"), ("previous", "Previous"), ("reboot", "After reboot"),
          ("compare", "Before and after"))
OPERATIONS = (("r", "read"), ("w", "write"), ("x", "execute / search"), ("delete", "delete or rename"))


def needs_consent(attempt) -> bool:
    return (attempt.is_open and attempt.mode not in (Attempt.Mode.FREE, Attempt.Mode.GUIDED)
            and not attempt.visualizer_viewed)


def _snapshots(attempt):
    """state -> (facts, label, tone)."""
    lab = attempt.lab
    generation = lab.generation if lab else None
    seen = list(attempt.observations.all())
    found = {}

    def labelled(item):
        when = item.taken_at.strftime("%H:%M:%S UTC")
        if item.generation != generation:
            return item.facts, f"Stale: observed {when}, before the machine was reset or restored", "warn"
        what = "Observed after the grading reboot" if item.kind == Observation.Kind.POST_REBOOT else "Observed"
        return item.facts, f"{what} at {when}", "ok"

    normal = [o for o in seen if o.kind == Observation.Kind.OBSERVED]
    if lab and lab.baseline and not lab.is_simulated:
        found["initial"] = (lab.baseline, "Observed when the exercise was prepared", "ok")
    if normal:
        found["current"] = labelled(normal[0])
    if len(normal) > 1:
        found["previous"] = labelled(normal[1])
    after = next((o for o in seen if o.kind == Observation.Kind.POST_REBOOT), None)
    if after:
        found["reboot"] = labelled(after)
    return found


def _chain(facts, target):
    above = (facts.get("parents") or {}).get(target)
    obj = (facts.get("paths") or {}).get(target)
    if not obj or not obj.get("exists"):
        return None
    return [*(above or []), dict(obj, path=target)]


def _permissions(facts, params):
    paths = [p for p, o in (facts.get("paths") or {}).items() if o.get("exists")]
    if not paths:
        return {"objects": [], "missing": list(facts.get("paths") or {})}
    users = {name: u for name, u in (facts.get("users") or {}).items() if u.get("exists")}
    names = [*users, "root"]
    target = params.get("path") if params.get("path") in paths else max(paths, key=len)
    user = params.get("user") if params.get("user") in names else names[0]
    op = params.get("op") if params.get("op") in dict(OPERATIONS) else "r"
    chain = [dict(item) for item in _chain(facts, target)]
    obj, changed = chain[-1], []
    mode = (params.get("mode") or "").strip()
    if mode and len(mode) <= 4 and all(c in "01234567" for c in mode):
        if int(mode, 8) != obj["mode"]:
            changed.append(f"mode {obj['mode']:04o} → {int(mode, 8):04o}")
            obj["mode"] = int(mode, 8)
    for field in ("owner", "group"):
        value = (params.get(field) or "").strip()[:32]
        if value and value != obj[field]:
            changed.append(f"{field} {obj[field]} → {value}")
            obj[field] = value
    info = users.get(user, {})
    verdict = dac.evaluate(user, info.get("groups", []), chain, op)
    # The collector's key ends with the group left out of the test, empty here.
    actual = None if changed else (facts.get("access") or {}).get(" ".join((user, op, target, "")))
    return {
        "objects": [dict(path=p, **dac.matrix(facts["paths"][p])) for p in sorted(paths)],
        "missing": [p for p, o in facts["paths"].items() if not o.get("exists")],
        "selected": {"path": target, "user": user, "op": op, **dac.matrix(obj), "owner": obj["owner"],
                     "group": obj["group"], "mode": f"{obj['mode']:04o}", "groups": info.get("groups", [])},
        "paths": sorted(paths), "users": names, "operations": OPERATIONS, "verdict": verdict, "changed": changed,
        "actual": actual, "partial": target not in (facts.get("parents") or {}),
    }


def _permission_changes(before, after):
    found = []
    for path in sorted(set(before.get("paths", {})) | set(after.get("paths", {}))):
        a, b = before.get("paths", {}).get(path, {}), after.get("paths", {}).get(path, {})
        if not a.get("exists") or not b.get("exists"):
            if a.get("exists") != b.get("exists"):
                found.append({"what": path, "change": "added" if b.get("exists") else "removed", "details": ""})
            continue
        parts = [f"{k}: {a.get(k)} → {b.get(k)}" for k in ("owner", "group") if a.get(k) != b.get(k)]
        if a.get("mode") != b.get("mode"):
            parts.append(f"mode: {a['mode']:04o} → {b['mode']:04o}")
        parts += [f"{k}: {a.get(k) or 'none'} → {b.get(k) or 'none'}" for k in ("acl", "default_acl")
                  if a.get(k) != b.get(k)]
        if parts:
            found.append({"what": path, "change": "changed", "details": "; ".join(map(str, parts))})
    return found


def context(attempt, exercise, params) -> dict:
    base = {"attempt": attempt, "family": attempt.family, "refusal": ""}
    if attempt.mode == Attempt.Mode.EXAM:
        return {**base, "refusal": observe.refusal(attempt)}
    if needs_consent(attempt):
        return {**base, "consent": True}
    snapshots = _snapshots(attempt)
    state = params.get("state") if params.get("state") in dict(STATES) else (
        "current" if "current" in snapshots else "initial")
    lab = attempt.lab
    busy = bool(lab) and lab.jobs.filter(status__in=["queued", "running"]).exists()
    base.update(state=state, states=[(key, label, key in snapshots or key in ("initial", "compare"))
                                     for key, label in STATES],
                observe_refusal=observe.refusal(attempt), busy=busy,
                observing=busy and lab.jobs.filter(operation="observe", status__in=["queued", "running"]).exists())
    facts, label, tone = snapshots.get(state, (None, "", ""))
    if state == "compare":
        end = snapshots.get("current") or snapshots.get("reboot")
        start = snapshots.get("initial")
        if not start or not end:
            return {**base, "label": "Unavailable: refresh the system state first", "tone": "warn"}
        if attempt.family == "lvm":
            before, after = (visual.lvm(s[0].get("storage", {})) for s in (start, end))
            rows = visual.changes(before, after) if before and after else None
        else:
            rows = _permission_changes(start[0], end[0]) + overview.changes(start[0], end[0])
        return {**base, "label": f"{start[1]}, compared with: {end[1].lower()}", "tone": end[2], "changes": rows}
    if attempt.family == "lvm":
        drawing = visual.lvm(facts.get("storage", {})) if facts else None
        if drawing is None and state == "initial" and exercise:
            drawing, label, tone = visual.conceptual(exercise.diagram), "Conceptual: the layout the exercise " \
                "describes, not read from a machine", "info"
        if drawing is None:
            label, tone = label or "Unavailable: nothing has been observed for this view", "warn"
        return {**base, "label": label, "tone": tone, "drawing": drawing}
    if facts is None:
        why = ("Unavailable: this lab is simulated, so there are no real files to read" if lab and lab.is_simulated
               else "Unavailable: nothing has been observed for this view")
        return {**base, "label": why, "tone": "warn"}
    query = {k: params.get(k, "") for k in ("path", "user", "op", "mode", "owner", "group")}
    tables = overview.sections(facts)
    # The permission explorer is for files; other subjects get it only when the exercise has some.
    perm = _permissions(facts, query) if attempt.family == "permissions" or facts.get("paths") or not tables else None
    return {**base, "label": label, "tone": tone, "perm": perm, "query": query, "tables": tables}
