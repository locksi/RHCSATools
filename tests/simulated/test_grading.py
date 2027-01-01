"""Submitting and grading through the application, the job queue and real labd, with a fake
hypervisor whose guest answers with evidence recorded from real guests (or with rubbish).

This tests plumbing and safety rules. That real Linux systems are judged correctly is
tests/virtualization/test_grading_real.py.
"""
import datetime as dt
import json
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.states import SkillState
from apps.exercises import services as exercises
from apps.exercises.models import Attempt
from apps.grading import evidence, services
from apps.grading.models import Evidence, Mistake, ReviewItem, Submission
from apps.labs import jobs
from apps.labs import services as labs
from apps.labs.models import LabEnvironment, LabJob
from apps.labs.providers.libvirt import LibvirtProvider

pytestmark = pytest.mark.django_db
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "facts"


class Bench:
    """One exercise on the fake host, answering with a recorded state."""

    def __init__(self, user, host, family, scenario, mode="independent"):
        self.data = json.loads((FIXTURES / f"{family}-{scenario}.json").read_text())
        self.user, self.host = user, host
        host.facts = lambda boot: self.data["baseline"]
        self.attempt = exercises.start(user, mode, family, self.data["level"], scenario=scenario,
                                       seed=self.data["seed"])

    def guest_shows(self, state):
        answers = self.data["states"][state]["facts"]
        start = self.host.boots_done
        self.host.facts = lambda boot: answers[min(boot - start, len(answers) - 1)]

    def submit(self, state=None, kind="final"):
        if state:
            self.guest_shows(state)
        self.attempt.refresh_from_db()
        return services.submit(self.user, self.attempt, kind)


@pytest.fixture
def bench(user, curriculum, real_lab_settings, settings):
    settings.RHCSA_BOOT_POLL_SECONDS = 0.05
    settings.RHCSA_BOOT_TIMEOUT_SECONDS = 2
    host = real_lab_settings.host
    host.boot_text = b"server login: "

    def build(family="permissions", scenario="build", mode="independent"):
        return Bench(user, host, family, scenario, mode)

    return build


def test_unsolved_partial_and_correct_with_history(bench, user):
    b = bench()
    assert b.attempt.setup_state == "ready" and b.attempt.lab.baseline
    first = b.submit("untouched")
    assert first.status == "graded" and not first.passed and first.earned == 0
    partial = b.submit("partial")
    assert 0 < partial.earned < partial.possible and not partial.passed
    solved = b.submit("reference")
    assert solved.passed and solved.earned == solved.possible
    assert [s.number for s in b.attempt.submissions.all()] == [3, 2, 1]
    row = Evidence.objects.get(user=user, skill="perms.change")
    assert (row.first_outcome, row.final_outcome, row.submission_count, row.independent) == ("failed", "passed", 3,
                                                                                             False)
    exercises.end(user, b.attempt, done=True)
    assert b.attempt.status == Attempt.Status.PASSED


def test_an_unaided_first_pass_counts_once_and_is_not_mastery(bench, user, curriculum):
    b = bench()
    assert b.submit("reference").passed
    assert Evidence.objects.filter(user=user, independent=True).exists()
    states = evidence.skill_states(user, curriculum)
    assert SkillState.MASTERED not in states.values() and SkillState.PRACTISING in states.values()
    item = ReviewItem.objects.get(user=user, skill="perms.change")
    assert item.due == timezone.localdate() + dt.timedelta(days=1)
    b.submit("reference")  # submitting the same work again adds no success and does not move the ladder
    assert Evidence.objects.filter(user=user, skill="perms.change").count() == 1
    assert ReviewItem.objects.get(pk=item.pk).due == item.due


@pytest.mark.parametrize("how", ["solution", "hint", "guided", "concept"])
def test_help_is_never_independent_evidence(bench, user, how):
    b = bench(mode="guided" if how == "guided" else "independent")
    if how == "solution":
        for level in range(1, 6):
            exercises.request_hint(b.attempt, level, confirmed=True)
    elif how == "hint":
        exercises.request_hint(b.attempt, 1)
    elif how == "concept":
        exercises.view_concept(b.attempt)
    assert b.submit("reference").passed
    assert not Evidence.objects.filter(user=user, independent=True).exists()
    assert evidence.summary(user, None)["assisted"] > 0 and evidence.summary(user, None)["independent"] == 0


def test_exam_conditions_allow_one_submission_and_no_help(bench):
    b = bench(mode="exam")
    with pytest.raises(exercises.ExerciseError, match="exam"):
        exercises.request_hint(b.attempt, 1)
    with pytest.raises(services.GradingError, match="Exam"):
        b.submit("untouched", kind="check")
    b.submit("partial")
    with pytest.raises(services.GradingError, match="has been submitted"):
        b.submit("reference")


def test_mistakes_are_not_duplicated(bench, user):
    b = bench()
    b.submit("partial")
    count = Mistake.objects.count()
    b.submit("partial")
    assert Mistake.objects.count() == count > 0
    assert set(Mistake.objects.values_list("occurrences", "status")) == {(1, "open")}
    # Fixed after feedback: recorded as corrected (a 1E status), and still unproven until shown again.
    assert b.submit("reference").passed
    assert set(Mistake.objects.values_list("status", flat=True)) == {"corrected"}
    assert Mistake.objects.filter(status__in=Mistake.UNPROVEN).count() == count


def test_persistence_is_checked_after_a_real_restart_with_a_checkpoint(bench):
    b = bench("lvm", "xfs-short")
    boots = b.host.boots_done
    result = b.submit("repaired")
    assert result.passed and result.persistence == "persisted" and result.checkpoint
    assert b.host.boots_done == boots + 1
    check = b.submit("repaired", kind="check")
    assert check.persistence == "not_run" and not check.passed and b.host.boots_done == boots + 1


def test_emergency_mode_is_a_failure_and_offers_recovery(bench, user):
    b = bench("lvm", "xfs-short")
    b.guest_shows("repaired")
    b.host.boot_text = b"You are in emergency mode. Give root password for maintenance"
    result = b.submit()
    assert result.status == "graded" and result.persistence == "boot_failed" and not result.passed
    b.attempt.refresh_from_db()
    assert b.attempt.lab.status == "running"  # the console stays usable for the repair
    generation = b.attempt.lab.generation
    services.recover(user, b.attempt)
    b.attempt.lab.refresh_from_db()
    assert b.attempt.lab.generation == generation + 1


def _unchanged_by(b, result):
    # Whatever could still be judged is shown, but no mark is lost and nothing is recorded.
    assert result.status == "incomplete" and not result.passed and result.earned == result.possible
    assert not Evidence.objects.exists() and not Mistake.objects.exists() and not ReviewItem.objects.exists()
    b.attempt.refresh_from_db()
    assert b.attempt.is_open


def test_a_silent_guest_costs_nothing(bench):
    b = bench()
    b.host.facts = None
    _unchanged_by(b, b.submit())


@pytest.mark.parametrize("reply", ["", "not-base64!", "aGVsbG8=", "H4sIAAAAAAAAA6tWUEpUslIwqgUA"])
def test_a_malformed_answer_costs_nothing(bench, reply):
    b = bench()
    b.host.raw_reply = reply
    _unchanged_by(b, b.submit())


@pytest.mark.parametrize("failure", ["no login prompt", "shutdown refused", "did not reboot"])
def test_a_failed_reboot_for_our_reasons_costs_nothing(bench, failure):
    b = bench("lvm", "xfs-short")
    b.guest_shows("repaired")
    if failure == "no login prompt":
        b.host.boot_text = b"still starting"
    elif failure == "shutdown refused":
        b.host.fail_on = {"shutdown", "destroy"}
    else:
        same = b.data["states"]["repaired"]["facts"][0]
        b.host.facts = lambda boot: same
    result = b.submit()
    assert result.persistence == "error"
    _unchanged_by(b, result)


def test_only_one_grading_at_a_time_and_nothing_may_disturb_it(bench, user, settings):
    b = bench()
    b.guest_shows("reference")
    settings.RHCSA_JOBS_INLINE = False  # leave the job in the queue, as with a worker
    queued = b.submit()
    assert queued.status == "queued"
    with pytest.raises(services.GradingError, match="already running"):
        b.submit()
    for attempt_it in (lambda: exercises.reset(user, b.attempt), lambda: exercises.end(user, b.attempt, False)):
        with pytest.raises(exercises.ExerciseError, match="Grading is running"):
            attempt_it()
    for action in ("reset", "restore", "stop", "destroy"):
        with pytest.raises(labs.LabError):
            labs.perform(user, b.attempt.lab_id, action)
    jobs.execute(jobs.claim("test"))
    queued.refresh_from_db()
    assert queued.status == "graded" and queued.passed


@pytest.mark.parametrize("when", ["before it starts", "while it runs"])
def test_a_result_for_a_replaced_machine_is_discarded(bench, settings, monkeypatch, when):
    b = bench()
    b.guest_shows("reference")
    lab_id = b.attempt.lab_id
    settings.RHCSA_JOBS_INLINE = False
    queued = b.submit()

    def replace():  # as a reset or restore does
        lab = LabEnvironment.objects.get(pk=lab_id)
        LabEnvironment.objects.filter(pk=lab_id).update(generation=lab.generation + 1)

    if when == "before it starts":
        replace()
    else:
        collect = LibvirtProvider.collect_facts  # the fake host runs in another thread, without this database

        def collect_and_replace(self, ref, probe):
            facts = collect(self, ref, probe)
            replace()
            return facts

        monkeypatch.setattr(LibvirtProvider, "collect_facts", collect_and_replace)
    jobs.execute(jobs.claim("test"))
    queued.refresh_from_db()
    assert queued.status == "superseded" and not queued.passed and not Evidence.objects.exists()


def test_cancelled_grading_records_nothing(bench, user, settings):
    b = bench()
    settings.RHCSA_JOBS_INLINE = False
    queued = b.submit("reference")
    labs.cancel(user, b.attempt.lab.jobs.first().pk)
    queued.refresh_from_db()
    assert queued.status == "cancelled" and not Evidence.objects.exists()


def test_nobody_else_can_grade_read_or_recover(bench, client, other_user):
    b = bench()
    b.submit("partial")
    client.force_login(other_user)
    for name, args in [("submit", [b.attempt.pk]), ("cancel", [b.attempt.pk]), ("recover", [b.attempt.pk]),
                       ("explain", [b.attempt.pk, 1])]:
        assert client.post(reverse(f"grading:{name}", args=args), {"kind": "final"}).status_code == 404
    assert client.get(reverse("grading:compare"), {"a": b.attempt.pk, "b": b.attempt.pk}).status_code == 404
    with pytest.raises(services.GradingError):
        services.submit(other_user, b.attempt, "final")
    assert Submission.objects.count() == 1
    assert b"data-mistake" not in client.get(reverse("grading:mistakes")).content


def test_feedback_depends_on_the_mode(bench, auth_client):
    b = bench()
    b.submit("partial")
    url = reverse("exercises:workspace", args=[b.attempt.pk])
    why = b.attempt.submissions.get().results[0]["explanation"]
    page = auth_client.get(url).content.decode()
    assert "data-verdict" in page and "Observed" in page and why not in page
    solution = exercises.exercise_for(b.attempt).reference[-1]
    assert solution not in page
    auth_client.post(reverse("grading:explain", args=[b.attempt.pk, 1]))
    assert "<dt>Why</dt>" in auth_client.get(url).content.decode()


def test_pages_for_mistakes_reviews_comparison_and_dashboard(bench, auth_client, user):
    b = bench()
    b.submit("partial")
    b.submit("reference")
    assert b"data-mistake" in auth_client.get(reverse("grading:mistakes")).content
    mistake = Mistake.objects.first()
    auth_client.post(reverse("grading:cause", args=[mistake.pk]), {"cause": "rushed"})
    mistake.refresh_from_db()
    assert mistake.cause == "rushed"
    assert "Scheduled" in auth_client.get(reverse("grading:reviews")).content.decode()
    both = {"a": b.attempt.pk, "b": b.attempt.pk}
    assert auth_client.get(reverse("grading:compare"), both).status_code == 200
    body = auth_client.get(reverse("analytics:dashboard")).content.decode()
    assert 'data-stat="assisted"' in body and "open mistake" in body


def test_a_simulated_lab_is_never_graded(user, curriculum):
    attempt = exercises.start(user, "independent", "permissions", 1)
    with pytest.raises(services.GradingError, match="simulated"):
        services.submit(user, attempt, "final")
    assert not Submission.objects.exists() and not Evidence.objects.exists()


def row(outcome="passed", scenario="a", day=1, independent=True, hint=0, delayed=False, transfer=False):
    return Evidence(family="f", scenario=scenario, first_outcome=outcome, final_outcome=outcome,
                    independent=independent and outcome == "passed", hint_level=hint, delayed=delayed,
                    transfer=transfer, local_date=dt.date(2027, 1, day))


def test_states_follow_the_documented_gates():
    today = dt.date(2027, 1, 20)
    later = today + dt.timedelta(days=5)

    def state(rows, critical=False, due=later):
        return evidence.state_of(rows, critical, due, today)

    assert state([row("failed")]) == SkillState.LEARNING
    assert state([row()]) == SkillState.PRACTISING
    assert state([row(), row()]) == SkillState.PRACTISING  # one family only
    two = [row(), row(scenario="b")]
    assert state(two) == SkillState.INDEPENDENT
    assert state(two, due=today) == SkillState.REVIEW_DUE
    many = [row(scenario=s, day=d) for s, d in (("a", 1), ("b", 1), ("c", 2), ("a", 3), ("b", 3), ("c", 3))]
    many[3].transfer = True
    assert state(many) == SkillState.AWAITING_RETENTION
    many[4].delayed = True
    assert state(many) == SkillState.MASTERED
    assert state(many, critical=True) == SkillState.NEEDS_REMEDIATION
    assert state([*many, row("failed"), row("failed")]) == SkillState.NEEDS_REMEDIATION


def test_looking_at_the_machine_does_not_make_the_page_reload(bench, auth_client, user):
    attempt = bench("lvm", "new-volume").attempt
    job = LabJob.objects.create(lab=attempt.lab, owner=user, operation="observe", timeout_seconds=150,
                                status=LabJob.Status.RUNNING)
    url = reverse("exercises:status", args=[attempt.pk])
    assert auth_client.get(url).json()["busy"] is False
    LabJob.objects.filter(pk=job.pk).update(operation="reset")
    assert auth_client.get(url).json()["busy"] is True
