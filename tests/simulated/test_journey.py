"""The whole learner journey with a controlled clock: a mistake, its correction, unaided work,
scheduled reviews, delayed retention, transfer and only then mastery.

The guest answers are recordings from real AlmaLinux guests; the lab host is fake and the dates are
made up. This shows that the rules compose, not that anyone learned anything in nineteen days.
"""
import datetime as dt

import pytest
from django.utils import timezone

from apps.analytics import planner
from apps.core.states import SkillState
from apps.curriculum.models import Skill
from apps.exercises import services as exercises
from apps.grading import evidence
from apps.grading.models import Evidence, Mistake, ReviewItem

from .test_grading import bench  # noqa: F401

pytestmark = pytest.mark.django_db
SKILL = "perms.change"


class Clock:
    def __init__(self, monkeypatch):
        self.start, self.days = timezone.now(), 0
        real = timezone.now
        monkeypatch.setattr(timezone, "now", lambda: real() + dt.timedelta(days=self.days))

    def to(self, day):
        self.days = day


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


def correct_state(b):
    return next(name for name, state in b.data["states"].items() if state["passed"])


def solve(bench, user, scenario):  # noqa: F811
    b = bench("permissions", scenario)
    result = b.submit(correct_state(b))
    assert result.passed, (scenario, result.results)
    exercises.end(user, b.attempt, done=True)
    return b


def state(user, curriculum):
    return evidence.skill_states(user, curriculum)[Skill.objects.get(version=curriculum, slug=SKILL).pk]


def test_the_learner_journey_ends_in_mastery_only_when_every_gate_is_met(bench, user, curriculum, clock):  # noqa: F811
    # 1-4: an unfamiliar exercise, an intentional mistake, feedback, and it is written down.
    first = bench("permissions", "build")
    failed = first.submit("partial")
    assert not failed.passed and 0 < failed.earned < failed.possible
    mistakes = list(Mistake.objects.filter(user=user))
    assert mistakes and all(m.status == "open" and m.observed for m in mistakes)
    # 5: correcting it is recorded, and is not independent evidence.
    assert first.submit("reference").passed
    assert {m.status for m in Mistake.objects.filter(user=user)} == {"corrected"}
    assert not Evidence.objects.filter(user=user, skill=SKILL, independent=True).exists()
    exercises.end(user, first.attempt, done=True)

    # 6: a fresh scenario, unaided.
    solve(bench, user, "tighten")
    assert Evidence.objects.get(user=user, skill=SKILL, scenario="tighten").independent

    # 7: the review is scheduled and the planner asks for it when it is due, and keeps asking.
    due = ReviewItem.objects.get(user=user, skill=SKILL).due
    assert due > timezone.localdate()
    clock.to(3)
    for minutes in (30, 90):
        plan = planner.plan(user, minutes)
        listed = [i for i in [*plan["items"], *plan["deferred"]] if i["kind"] == "review"]
        assert any(SKILL in i["skills"] for i in listed), "an overdue review was dropped"

    seen = []
    for day, scenario in ((3, "handover"), (4, "publish"), (5, "team-file"), (6, "drop-box")):
        clock.to(day)
        solve(bench, user, scenario)
        seen.append(state(user, curriculum))
    # Five unaided successes on five kinds of problem over five days: still waiting for retention.
    assert SkillState.MASTERED not in seen
    assert seen[-1] in (SkillState.AWAITING_RETENTION, SkillState.REVIEW_DUE)
    rows = list(Evidence.objects.filter(user=user, skill=SKILL))
    assert not evidence.gates(rows, False)["G5"]

    # 8-10: after more than a week, an unfamiliar kind of problem, unaided.
    clock.to(19)
    assert state(user, curriculum) == SkillState.AWAITING_RETENTION  # the next review is weeks away
    solve(bench, user, "acl-exception")
    row = Evidence.objects.get(user=user, skill=SKILL, scenario="acl-exception")
    assert row.independent and row.delayed and row.transfer
    rows = list(Evidence.objects.filter(user=user, skill=SKILL))
    assert all(evidence.gates(rows, False).values())
    assert state(user, curriculum) == SkillState.MASTERED
    assert not Mistake.objects.filter(user=user, status__in=Mistake.ACTIVE).exists()
