"""Planning, review scheduling, confidence, coverage and what exam conditions withhold."""
import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.services import get_profile
from apps.analytics import insights, planner
from apps.exercises import coverage, recall
from apps.exercises import services as exercises
from apps.exercises.families import FAMILIES
from apps.grading import evidence
from apps.grading.models import Evidence, Mistake, ReviewItem

from .test_grading import bench  # noqa: F401
from .test_journey import clock, correct_state  # noqa: F401

pytestmark = pytest.mark.django_db
HX = {"HX-Request": "true"}


def test_every_covered_skill_has_enough_distinct_scenarios(curriculum):
    data = coverage.report(curriculum)
    covered = [row for row in data["rows"] if row["graded"]]
    # Some skills can be practised, but mastery also asks for an environment no exercise offers yet. Each must be
    # reported as incomplete, with exactly that reason, and no other skill may be.
    awaiting = {"boot.loader": "An exercise with the boot console", "time.client": "An exercise with a second host",
                "firewall.rules": "An exercise with a second host",
                "firewall.restrict": "An exercise with a second host",
                "net.routes": "An exercise with a second host", "net.troubleshoot": "An exercise with a second host",
                # Practised against services on the same guest; the curriculum asks for a second host.
                **dict.fromkeys(("ssh.client", "ssh.keys", "ssh.server", "ssh.transfer", "nfs.mount",
                                 "autofs.direct", "autofs.indirect"), "An exercise with a second host")}
    assert {row["slug"]: row["missing"] for row in covered if not row["achievable"]} == {
        slug: [reason] for slug, reason in awaiting.items()}
    assert covered and all(len(row["scenarios"]) >= 3 for row in covered)
    assert data["totals"]["achievable"] < data["totals"]["skills"]  # the rest is future work, and says so


def test_there_are_five_scenario_types_per_level_per_family():
    for module in FAMILIES.values():
        assert all(len(set(module.SCENARIOS[level])) >= 5 for level in (1, 2, 3))


def test_a_review_follows_confidence(user, curriculum):
    today = timezone.localdate()
    evidence._schedule(user, "perms.change", "failed", False, today, confidence=5)
    item = ReviewItem.objects.get(user=user)
    assert item.confident_miss and item.due == today + dt.timedelta(days=1)
    evidence._schedule(user, "perms.read", "passed", True, today, confidence=1)
    later = today + dt.timedelta(days=2)
    step = ReviewItem.objects.get(user=user, skill="perms.read").step
    evidence._schedule(user, "perms.read", "passed", True, later, confidence=2)
    assert ReviewItem.objects.get(user=user, skill="perms.read").step == step  # unsure: no promotion


def test_intervals_are_configurable(user, curriculum):
    profile = get_profile(user)
    profile.review_intervals = "2,5,9"
    profile.save()
    today = timezone.localdate()
    evidence._schedule(user, "perms.change", "passed", True, today)
    assert ReviewItem.objects.get(user=user).due == today + dt.timedelta(days=2)
    evidence._schedule(user, "perms.change", "passed", True, today + dt.timedelta(days=2))
    assert ReviewItem.objects.get(user=user).due == today + dt.timedelta(days=7)


@pytest.mark.parametrize("minutes", [15, 30, 45, 60, 90, 25, 200])
def test_a_plan_fits_the_time_and_every_item_says_why(user, curriculum, minutes):
    plan = planner.plan(user, minutes)
    assert plan["planned"] <= minutes
    assert all(item["reason"] and item["minutes"] > 0 for item in plan["items"])


def test_a_review_backlog_neither_vanishes_nor_pushes_out_new_material(user, curriculum):
    today = timezone.localdate()
    for slug in ("perms.change", "fs.fstab", "lvm.vg", "swap.manage", "users.ids"):
        ReviewItem.objects.create(user=user, skill=slug, due=today - dt.timedelta(days=9),
                                  last_reviewed=today - dt.timedelta(days=10), reason="Retention check")
    plan = planner.plan(user, 60)
    kinds = [i["kind"] for i in plan["items"]]
    assert kinds[0] == "review" and "new" in kinds
    assert plan["overdue_count"] == 5
    listed = {s for i in [*plan["items"], *plan["deferred"]] if i["kind"] == "review" for s in i["skills"]}
    assert listed == {"perms.change", "fs.fstab", "lvm.vg", "swap.manage", "users.ids"}


def test_an_open_exercise_comes_first(user, curriculum):
    attempt = exercises.start(user, "independent", "permissions", 1)
    first = planner.plan(user, 60)["items"][0]
    assert first["kind"] == "resume" and str(attempt.pk) in first["url"]


def test_a_missed_week_is_acknowledged_without_a_backlog(user, curriculum, clock):  # noqa: F811
    attempt = exercises.start(user, "independent", "permissions", 1)
    exercises.end(user, attempt, done=False)
    clock.to(10)
    assert planner.plan(user, 60)["away_days"] == 10


def test_confidence_is_compared_and_awards_nothing(bench, user, curriculum):  # noqa: F811
    b = bench()
    b.guest_shows("partial")
    b.attempt.refresh_from_db()
    from apps.grading import services

    services.submit(user, b.attempt, "final", confidence=5)
    data = insights.calibration(user)
    assert data["total"] == 1 and data["rows"][4]["percent"] == 0
    assert any("misconception" in f for f in data["findings"])
    assert not Evidence.objects.filter(user=user, skill="perms.change", independent=True).exists()


def test_a_mistake_that_comes_back_is_recurring(bench, user, curriculum, clock):  # noqa: F811
    b = bench()
    b.submit("partial")
    b.submit("reference")
    exercises.end(user, b.attempt, done=True)
    clock.to(2)
    again = bench()
    again.submit("partial")
    rows = list(Mistake.objects.filter(user=user))
    assert rows and all(m.status == "recurring" and m.recurrences == 1 and m.occurrences == 2 for m in rows)


def test_exam_conditions_show_no_picture_and_take_no_notes(bench, auth_client, user):  # noqa: F811
    b = bench(mode="exam")
    page = auth_client.get(reverse("exercises:workspace", args=[b.attempt.pk])).content.decode()
    for text in ("rtab-visual", "Reflect and transfer", "My note on this exercise", "Request hint"):
        assert text not in page
    url = reverse("exercises:visual", args=[b.attempt.pk])
    body = auth_client.get(url, headers=HX).content.decode()
    assert "not available under exam conditions" in body and "<svg" not in body
    auth_client.post(reverse("exercises:help", args=[b.attempt.pk, "visual"]), headers=HX)
    b.attempt.refresh_from_db()
    assert not b.attempt.visualizer_viewed
    refused = auth_client.post(reverse("exercises:observe", args=[b.attempt.pk]), headers=HX).content.decode()
    assert "not available" in refused and not b.attempt.observations.exists()


def test_opening_the_picture_is_help(bench, auth_client, user):  # noqa: F811
    b = bench()
    url = reverse("exercises:visual", args=[b.attempt.pk])
    assert "counts as help" in auth_client.get(url, headers=HX).content.decode()
    refused = auth_client.post(reverse("exercises:observe", args=[b.attempt.pk]), headers=HX).content.decode()
    assert "Open the visualization first" in refused
    auth_client.post(reverse("exercises:help", args=[b.attempt.pk, "visual"]), headers=HX)
    b.attempt.refresh_from_db()
    assert b.submit(correct_state(b)).assistance == "some help"
    assert not Evidence.objects.filter(user=user, independent=True).exists()


def test_a_reset_makes_what_was_seen_stale(bench, auth_client, user):  # noqa: F811
    b = bench()
    auth_client.post(reverse("exercises:help", args=[b.attempt.pk, "visual"]), headers=HX)
    b.guest_shows("partial")
    url = reverse("exercises:visual", args=[b.attempt.pk])
    seen = auth_client.post(reverse("exercises:observe", args=[b.attempt.pk]), headers=HX).content.decode()
    assert "Observed at" in seen
    exercises.reset(user, b.attempt)
    assert "Stale" in auth_client.get(url + "?state=current", headers=HX).content.decode()


def test_the_picture_belongs_to_its_owner(bench, client, other_user):  # noqa: F811
    b = bench()
    client.force_login(other_user)
    for name in ("visual", "observe"):
        method = client.get if name == "visual" else client.post
        assert method(reverse(f"exercises:{name}", args=[b.attempt.pk]), headers=HX).status_code == 404


def test_recall_practice_mixes_kinds_and_does_not_repeat_at_once(auth_client, user, curriculum):
    first = recall.pick(user, limit=4)
    assert len({card["kind"] for card in first}) == 4
    auth_client.post(reverse("grading:recall"), {"key": first[0]["key"], "rating": "3"})
    assert first[0]["key"] not in {card["key"] for card in recall.pick(user, limit=50)}


@pytest.mark.django_db
def test_breaks_are_not_filled_with_exercises(user):
    profile = get_profile(user)
    profile.focus_block_minutes, profile.break_minutes = 25, 5
    assert planner.working_minutes(profile, 60) == 50
    profile.save()
    assert planner.session_plan(user, 60)["minutes"] == 50
