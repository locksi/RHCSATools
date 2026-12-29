"""Skill states and the progression rule.

Only the vocabulary and the recommendation rule exist so far. States will be computed
from practical evidence once grading exists.

Prerequisites guide recommendations. They never lock a skill: anything can be opened,
practised or challenged, and doing so awards nothing for the skills skipped over.
"""
from django.db import models


class SkillState(models.TextChoices):
    NOT_ASSESSED = "not_assessed", "Not assessed"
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


def prerequisites_met(prerequisite_states) -> bool:
    return all(state in SATISFIES_PREREQUISITE for state in prerequisite_states)
