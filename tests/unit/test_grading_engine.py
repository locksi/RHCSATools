"""The grading engine on evidence recorded from real AlmaLinux guests, and on bad evidence.

tests/fixtures/facts/ is written by tests/virtualization/test_grading_real.py. Replaying it
shows the rules still reach the same verdicts; it does not boot anything.
"""
import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from apps.exercises import checks
from apps.exercises.families import FAMILIES, generate
from apps.grading import engine, schema
from labd import guest
from labd.errors import LabdError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "facts"
EVERY = [(key, level, scenario) for key, module in FAMILIES.items()
         for level, names in module.SCENARIOS.items() for scenario in names]


def recorded(family, scenario):
    return json.loads((FIXTURES / f"{family}-{scenario}.json").read_text())


def replay(data, state):
    exercise = generate(data["family"], data["level"], data["scenario"], data["seed"])
    checks = list(exercise.checks)
    facts = [schema.clean(f) for f in state["facts"]]
    results = engine.current_stage(checks, facts[0] if facts else None, data["baseline"])
    if len(facts) == 2:
        engine.reboot_stage(checks, results, facts[1], data["baseline"])
    elif state["persistence"] == "boot_failed":
        engine.reboot_without_evidence(results, boot_failed=True)
    return results


@pytest.mark.parametrize("family,level,scenario", EVERY)
def test_recorded_real_evidence_gets_the_same_verdicts(family, level, scenario):
    data = recorded(family, scenario)
    states = data["states"]
    assert states["untouched"]["earned"] == 0, "marks for doing nothing"
    assert not states["untouched"]["passed"] and any(s["passed"] for s in states.values())
    assert any(s["status"] == "graded" and not s["passed"] and name != "untouched"
               for name, s in states.items()) or scenario == "partitioned"
    for name, state in states.items():
        if state["status"] != "graded":
            continue
        results = replay(data, state)
        assert {r["key"]: r["status"] for r in results} == state["results"], name
        assert engine.score(results)["earned"] == state["earned"], name


@pytest.mark.parametrize("family,level,scenario", EVERY)
def test_missing_evidence_is_an_error_never_a_failure(family, level, scenario):
    exercise = generate(family, level, scenario, 7)
    empty = schema.clean({"v": 1, "boot_id": "x"})
    for facts in (None, empty):
        results = engine.current_stage(list(exercise.checks), facts, {})
        assert {r["status"] for r in results} <= {engine.ERROR, engine.NOT_RUN, engine.UNVERIFIABLE}
        totals = engine.score(results)
        assert totals["earned"] == totals["possible"] == 0 and not totals["passed"] and not totals["complete"]
        assert engine.skill_outcomes(results, final=True) == {}


@pytest.mark.parametrize("facts", [None, [], "ok", {"v": 2, "boot_id": "x"}, {"v": 1}, {"v": 1, "boot_id": 5}])
def test_an_answer_that_is_not_a_report_is_refused(facts):
    with pytest.raises(ValueError):
        schema.clean(facts)


def test_wrongly_shaped_parts_are_dropped():
    good = {"exists": True, "type": "file", "owner": "a", "group": "b", "mode": 0o640, "acl": [], "default_acl": []}
    cleaned = schema.clean({
        "v": 1, "boot_id": "x", "paths": {"/a": {**good, "mode": "640"}, "/b": good, "/c": {"exists": "no"}},
        "access": {"a r /b ": "yes", "b r /b ": True}, "storage": {"lvs": [{"vg": "x"}], "pvs": []},
        "users": "root", "extra": {"cmd": "rm"}})
    assert list(cleaned["paths"]) == ["/b"] and cleaned["access"] == {"b r /b ": True}
    assert cleaned["storage"]["lvs"] is None and cleaned["storage"]["pvs"] == [] and cleaned["users"] == {}
    assert "extra" not in cleaned


def test_weights_guards_mandatory_and_critical():
    def entry(status, weight=2, mandatory=True, critical=False):
        return {"status": status, "weight": weight, "mandatory": mandatory, "critical": critical}

    partial = engine.score([entry("pass", 3), entry("fail", 1), entry("pass", 0)])
    assert (partial["earned"], partial["possible"], partial["passed"]) == (3, 4, False)
    optional = engine.score([entry("pass"), entry("fail", 1, mandatory=False)])
    assert optional["passed"] and (optional["earned"], optional["possible"]) == (2, 3)
    critical = engine.score([entry("pass"), entry("fail", 0, mandatory=False, critical=True)])
    assert critical["critical"]
    unsure = engine.score([entry("pass"), entry("unverifiable", 0), entry("error", 2)])
    assert not unsure["complete"] and unsure["possible"] == 2


@pytest.mark.parametrize("spec", [
    {"paths": ["/etc/shadow"]}, {"paths": ["/srv/a; id"]}, {"users": ["root"]}, {"run": ["id"]},
    {"access": [{"user": "alice", "op": "s", "path": "/srv/a"}]},
    {"access": [{"user": "alice", "op": "r", "path": "/srv/a", "cmd": "x"}]},
    {"sandbox": [{"dir": "/", "first": "alice", "second": "brian"}]},
])
def test_a_probe_names_things_and_cannot_say_what_to_run(spec):
    with pytest.raises(LabdError):
        guest.probe(spec)


def test_the_collector_reads_without_changing(tmp_path):
    """The script labd sends, run here on real files. Behaviour tests need root and are left to the guests."""
    target = tmp_path / "f"
    target.write_text("data\n")
    target.chmod(0o640)
    probe = {"paths": [str(target), str(tmp_path / "gone")], "users": ["root", "nobody-here"]}
    source = guest.COLLECTOR.replace("__PROBE__", base64.b64encode(json.dumps(probe).encode()).decode())
    before = (target.stat().st_mtime_ns, target.stat().st_mode)
    done = subprocess.run([sys.executable, "-I", "-c", source], capture_output=True, text=True, check=True)
    facts = schema.clean(json.loads(done.stdout))
    assert facts["paths"][str(target)]["mode"] == 0o640 and facts["paths"][str(target)]["sha256"]
    assert facts["paths"][str(tmp_path / "gone")] == {"exists": False}
    assert facts["users"]["root"]["exists"] and not facts["users"]["nobody-here"]["exists"]
    assert before == (target.stat().st_mtime_ns, target.stat().st_mode)


def test_data_on_an_unmounted_volume_is_not_called_destroyed():
    check = checks.contents("/srv/x/f", "abc", volume=("/srv/x", "vg", "lv"), area="Preserving data", skills=())
    volume = {"vg": "vg", "lv": "lv", "dm": "/dev/dm-0"}

    def judge(lvs, mounted, device="/dev/dm-0", entry=None):
        facts = {"storage": {"lvs": lvs}, "mounts": {"/srv/x": {"mounted": mounted, "device": device}},
                 "paths": {"/srv/x/f": entry or {"exists": False}}}
        return check.test(facts, {})[0]

    assert judge([volume], mounted=False) is None
    assert judge([volume], mounted=True, device="/dev/dm-1") is None  # another volume is mounted there
    assert judge([volume], mounted=True) is False  # the right volume, and the file is gone
    assert judge([], mounted=False) is False  # the volume itself is gone
    assert judge([volume], mounted=True, entry={"exists": True, "type": "file", "sha256": "abc"}) is True
