"""Turns facts into per-requirement results. Pure: no database, no guest."""
import logging

from apps.exercises.checks import CURRENT, REBOOT, Unknown

VERSION = "1.1"
logger = logging.getLogger(__name__)

PASS, FAIL, NOT_RUN, ERROR, UNVERIFIABLE = "pass", "fail", "not_run", "error", "unverifiable"
NO_EVIDENCE = "the machine gave no usable evidence for this"


def judge(check, facts, baseline):
    """(status, observed). Nothing that goes wrong on our side becomes the learner's failure."""
    try:
        ok, observed = check.test(facts, baseline or {})
    except (KeyError, Unknown):
        return ERROR, NO_EVIDENCE
    except Exception:
        logger.exception("Check %s failed to run", check.key)
        return ERROR, NO_EVIDENCE
    return {True: PASS, False: FAIL, None: UNVERIFIABLE}[ok], str(observed)[:300]


def _entry(check, status, observed):
    return {"key": check.key, "requirement": check.requirement, "expected": check.expected, "status": status,
            "observed": observed, "before_reboot": None if check.stage == REBOOT else status,
            "after_reboot": None, "after_observed": "", "follows": list(check.follows), "weight": check.weight,
            "mandatory": check.mandatory, "critical": check.critical, "stage": check.stage,
            "area": check.area, "concept": check.concept, "explanation": check.explanation,
            "skills": list(check.skills)}


def current_stage(checks, facts, baseline, error="") -> list[dict]:
    results = []
    for check in checks:
        if check.stage == REBOOT:
            results.append(_entry(check, NOT_RUN, "checked after a reboot"))
        elif facts is None:
            results.append(_entry(check, ERROR, error or NO_EVIDENCE))
        else:
            results.append(_entry(check, *judge(check, facts, baseline)))
    return results


def reboot_stage(checks, results, facts, baseline) -> str:
    """Judge everything again on the rebooted machine. Returns the persistence result.

    What was right before the reboot stays on record. Where a requirement about persistence
    already reports the loss of a mount, that loss is not marked against other requirements too.
    """
    after = [judge(check, facts, baseline) for check in checks]
    reported = {mount for check, (status, _) in zip(checks, after, strict=True)
                if check.stage == REBOOT and status == FAIL for mount in check.needs.get("mounts", ())}
    temporary = False
    for check, entry, (status, observed) in zip(checks, results, after, strict=True):
        entry["after_reboot"], entry["after_observed"] = status, observed
        if check.stage == REBOOT:
            entry["status"], entry["observed"] = status, observed
            temporary = temporary or status == FAIL
        elif entry["status"] == PASS and status == FAIL:
            temporary = True
            if not reported & set(check.needs.get("mounts", ())):
                entry["status"] = FAIL
                entry["observed"] = f"correct before the reboot; afterwards: {observed}"[:300]
        elif entry["status"] == ERROR:
            entry["status"], entry["observed"] = status, observed
    statuses = [e["after_reboot"] for e in results]
    if temporary:
        return "temporary"
    return "error" if ERROR in statuses else "persisted"


def reboot_without_evidence(results, boot_failed: bool) -> str:
    for entry in results:
        if entry["stage"] == CURRENT:
            continue
        if boot_failed:
            entry["status"] = entry["after_reboot"] = FAIL
            entry["observed"] = entry["after_observed"] = "the machine stopped in emergency mode while booting"
        else:
            entry["status"] = entry["after_reboot"] = ERROR
            entry["observed"] = entry["after_observed"] = "the machine could not be examined after the reboot"
    return "boot_failed" if boot_failed else "error"


def consequences(results) -> set:
    """Keys of failures that another failure already explains. They cost nothing extra."""
    failed = {r.get("key") for r in results if r["status"] == FAIL and r["weight"]} - {None}
    return {r.get("key") for r in results if r["status"] == FAIL and failed & set(r.get("follows", ()))}


def score(results) -> dict:
    """Marks count only where there was a verdict. A guard (weight 0) earns nothing but can fail.
    A pass needs every mandatory and critical requirement to have been seen to hold."""
    explained = consequences(results)
    judged = [r for r in results if r["status"] in (PASS, FAIL) and r.get("key") not in explained]
    required = [r for r in results if r["mandatory"] or r["critical"]]
    return {
        "earned": sum(r["weight"] for r in judged if r["status"] == PASS),
        "possible": sum(r["weight"] for r in judged),
        "passed": bool(judged) and all(r["status"] == PASS for r in required),
        "critical": any(r["critical"] and r["status"] == FAIL for r in results),
        "partial": any(r["status"] in (ERROR, NOT_RUN, UNVERIFIABLE) for r in required),
        # Whether there is enough to call this graded at all.
        "complete": not any(r["status"] == ERROR for r in results if r["mandatory"]),
    }


def skill_outcomes(results, final: bool) -> dict:
    """{skill: "passed" | "failed"}; a skill with anything unknown is left out."""
    skills: dict = {}
    for entry in results:
        for skill in entry["skills"]:
            skills.setdefault(skill, []).append(entry)
    outcomes = {}
    for skill, entries in skills.items():
        # Only a requirement worth marks can show a skill: a guard holds on an untouched machine.
        worth = any(e.get("weight") for e in entries)
        required = [e["status"] for e in entries if e["mandatory"] or e["critical"]]
        if FAIL in required:
            outcomes[skill] = "failed"
        elif final and worth and required and all(s == PASS for s in required):
            outcomes[skill] = "passed"
    return outcomes
