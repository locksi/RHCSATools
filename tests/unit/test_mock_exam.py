"""The mock exam: composition, restrictions, the server's clock and where its evidence goes."""
import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.exercises import exam, exams, services, study_plan
from apps.exercises.families import FAMILIES
from apps.exercises.models import Attempt, ExamSession
from apps.grading import engine, evidence
from apps.grading.models import Evidence, Submission
from apps.labs import services as labs
from labd.guest import probe, setup_script

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("level", exam.SIZES)
def test_composed_exams_are_deterministic_and_fit_one_machine(level):
    for seed in range(15):
        exercise = exam.compose(level, seed)
        assert exam.compose(level, seed).requirements == exercise.requirements
        assert len(exercise.parts) == len(exam.SIZES[level][2])
        assert len({part.family for part in exercise.parts}) == len(exercise.parts)
        setup_script(exercise.setup, ["disk1", "disk2"])
        probe(exercise.probe)
        assert {exam.task_of(check.key) for check in exercise.checks} == set(range(1, len(exercise.parts) + 1))


def test_an_exam_offers_no_help(client, user):
    client.force_login(user)
    attempt = exams.start(user, 1, seed=1)
    assert attempt.mode == Attempt.Mode.EXAM
    assert services.exercise_for(attempt).hints == ()
    for url in (reverse("academy:home"), reverse("grading:mistakes")):
        response = client.get(url)
        assert response.status_code == 302 and str(attempt.pk) in response.url
    services.sync(attempt)
    html = client.get(reverse("exercises:workspace", args=[attempt.pk])).content.decode()
    assert "Concept diagram" not in html and 'data-exam="1"' in html and 'id="exam-clock"' in html
    for action in ("hint", "concept", "visual"):
        assert client.post(reverse("exercises:help", args=[attempt.pk, action]), {"level": 1}).status_code == 404
    page = client.get(reverse("exercises:workspace", args=[attempt.pk])).content.decode()
    assert "Task 4" in page and "Time left" in page and "One correct solution" not in page


def test_the_clock_is_the_servers(client, user):
    client.force_login(user)
    attempt = exams.start(user, 1, minutes=20, seed=2)
    session = ExamSession.objects.get(attempt=attempt)
    assert 0 < session.seconds_left() <= 20 * 60
    assert not exams.enforce(user)
    ExamSession.objects.filter(pk=session.pk).update(deadline=timezone.now() - dt.timedelta(seconds=1))
    assert exams.enforce(user)
    data = client.get(reverse("exercises:exam_time", args=[attempt.pk])).json()
    assert data == {"seconds_left": 0, "expired": True}


def test_flags_are_kept_and_never_graded(client, user):
    client.force_login(user)
    attempt = exams.start(user, 1, seed=3)
    url = reverse("exercises:exam_mark", args=[attempt.pk])
    client.post(url, {"field": "flags", "number": 2})
    client.post(url, {"field": "done", "number": 1})
    session = ExamSession.objects.get(attempt=attempt)
    assert (session.flags, session.done) == ([2], [1])
    assert not attempt.evidence.exists()


def test_another_learner_cannot_see_an_exam(client, user, other_user):
    attempt = exams.start(user, 1, seed=4)
    client.force_login(other_user)
    assert client.get(reverse("exercises:exam_result", args=[attempt.pk])).status_code == 404


def test_every_task_area_is_a_known_family():
    for _title, _minutes, slots in exam.SIZES.values():
        assert {area for slot in slots for area in slot} <= set(FAMILIES)


def test_exam_evidence_belongs_to_the_task_it_came_from(client, user):
    """A mock pass must count like practice of that problem, not like an unknown 'mock' problem."""
    attempt = exams.start(user, 1, seed=5)
    exercise = services.exercise_for(attempt)
    results = engine.current_stage(exercise.checks, None, {})
    for entry in results:
        entry.update(status=engine.PASS, observed="as required")
    submission = Submission.objects.create(
        user=user, attempt=attempt, number=1, kind=Submission.Kind.FINAL, status=Submission.Status.GRADED,
        lab_id=attempt.lab_id, machine_id=attempt.lab.machines.first().pk, generation=1, mode=attempt.mode,
        results=results, assistance="no help", persistence=Submission.Persistence.PERSISTED,
        engine_version=engine.VERSION, passed=True,
        **{k: v for k, v in engine.score(results).items() if k in ("earned", "possible")})
    evidence.record(submission, exercise)
    families = {row.family for row in Evidence.objects.filter(attempt=attempt)}
    assert families <= {part.family for part in exercise.parts} and len(families) > 1
    table = exam.domains(exercise, results)
    assert all(row["met"] and row["earned"] == row["possible"] for row in table)
    client.force_login(user)
    page = client.get(reverse("exercises:exam_result", args=[attempt.pk])).content.decode()
    assert "100%" in page and "not a Red Hat score" in page


def test_the_study_plan_uses_only_what_was_checked():
    exercise = exam.compose(exam.DIAGNOSTIC, 7)
    results = engine.current_stage(exercise.checks, None, {})
    for entry in results:
        entry.update(status=engine.FAIL if exam.task_of(entry["key"]) == 1 else engine.PASS)
    plan = study_plan.build(exercise, results, {"1": 5, "2": 1})
    assert [task["number"] for task in plan["weak"]] == [1]
    assert plan["weak"][0]["calibration"].startswith("Confident")
    assert plan["tasks"][1]["calibration"].startswith("Met")


def test_a_running_exam_is_not_stopped_for_being_quiet(user):
    attempt = exams.start(user, exam.DIAGNOSTIC, minutes=240, seed=8)
    session = ExamSession.objects.get(attempt=attempt)
    attempt.lab.refresh_from_db()
    assert attempt.lab.expires_at > session.deadline
    assert labs.stop_idle(timezone.now() + dt.timedelta(minutes=200)) == 0


@pytest.mark.parametrize("level", sorted(exam.SIZES))
def test_no_exam_asks_for_something_a_restart_destroys(level):
    for seed in range(30):
        for part in exam.compose(level, seed).parts:
            kinds = {q[0] for check in part.checks for q in check.needs.get("queries", ())}
            assert "proc" not in kinds and (part.family, part.scenario_key) != ("remote", "nfs-mount")
