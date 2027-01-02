from apps.exercises import overview

BEFORE = {"users": {"kim": {"exists": False}}, "queries": {"addresses": ["lo 127.0.0.1/8"], "boolean x": "off"}}
AFTER = {"users": {"kim": {"exists": True, "uid": 1200, "primary": "kim", "groups": ["kim", "ops"],
                           "shell": "/bin/bash"}},
         "queries": {"addresses": ["lo 127.0.0.1/8"], "boolean x": "on", "odd thing": None}}


def test_observations_are_grouped_by_subject():
    tables = {t["title"]: t["rows"] for t in overview.sections(AFTER)}
    assert list(tables) == ["Accounts", "Network", "SELinux and firewall", "Other observations"]
    assert "also in ops" in tables["Accounts"][0]["value"]
    assert tables["Other observations"] == [{"name": "odd thing", "value": "not there"}]


def test_only_what_differs_is_listed():
    rows = {r["what"]: r["change"] for r in overview.changes(BEFORE, AFTER)}
    assert rows == {"Accounts: kim": "changed", "SELinux and firewall: boolean x": "changed",
                    "Other observations: odd thing": "added"}
    assert overview.sections({}) == []
