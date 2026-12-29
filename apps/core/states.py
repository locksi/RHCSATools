"""Skill states and the progression rule.

Only the vocabulary and the unlock rule exist so far. States are computed from
practical evidence starting in Milestone 3.
"""
from django.db import models


class SkillState(models.TextChoices):
    NOT_ASSESSED = "not_assessed", "Not assessed"
    PREREQUISITE_REQUIRED = "prerequisite_required", "Prerequisite required"
    INTRODUCED = "introduced", "Introduced"
    LEARNING = "learning", "Learning"
    PRACTISING = "practising", "Practising"
    INDEPENDENT = "independent", "Independent"
    AWAITING_RETENTION = "awaiting_retention", "Awaiting retention check"
    MASTERED = "mastered", "Mastered"
    REVIEW_DUE = "review_due", "Review due"
    NEEDS_REMEDIATION = "needs_remediation", "Needs remediation"


# A prerequisite counts as met once independence has been demonstrated.
SATISFIES_PREREQUISITE = frozenset({
    SkillState.INDEPENDENT,
    SkillState.AWAITING_RETENTION,
    SkillState.MASTERED,
    SkillState.REVIEW_DUE,
})


def resolve_state(earned_state, prerequisite_states):
    """Apply prerequisite locking to the state a skill has earned."""
    if any(state not in SATISFIES_PREREQUISITE for state in prerequisite_states):
        return SkillState.PREREQUISITE_REQUIRED
    return earned_state
