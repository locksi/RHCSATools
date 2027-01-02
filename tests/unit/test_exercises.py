"""Exercise generation, help, records and study time, on the simulated provider."""
import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.exercises import services, study
from apps.exercises.families import FAMILIES, generate, new_variation
from apps.exercises.models import Attempt, HintUse, Reflection, StudyInterval
from apps.labs import services as labs
from apps.labs.models import LabEnvironment
from labd.errors import LabdError
from labd.guest import setup_script

pytestmark = pytest.mark.django_db
Status = Attempt.Status
EVERY = [(key, level, scenario) for key, module in FAMILIES.items()
         for level, names in module.SCENARIOS.items() for scenario in names]


@pytest.mark.parametrize("family,level,scenario", EVERY)
def test_generation_is_reproducible_valid_and_complete(family, level, scenario):
    titles = set()
    for seed in range(60):
        exercise = generate(family, level, scenario, seed)
        assert exercise == generate(family, level, scenario, seed)
        script = setup_script(exercise.setup, ["disk1", "disk2"])  # accepted by the host's validator
        assert "status ok" in script
        assert len(exercise.hints) == 5 and exercise.reference and exercise.verify
        assert exercise.reference[-1] in exercise.hints[4]
        text = " ".join([exercise.title, exercise.scenario, *exercise.requirements, *exercise.constraints])
        for command in exercise.reference:
            assert command not in text  # the problem statement does not give the answer away
        titles.add((exercise.title, exercise.requirements))
    assert len(titles) > 3


@pytest.mark.parametrize("family", list(FAMILIES))
@pytest.mark.parametrize("level", [1, 2, 3])
def test_a_fresh_variation_changes_the_problem(family, level):
    first = new_variation(family, level)
    for _ in range(5):
        second = new_variation(family, level, first)
        assert second.scenario_key != first.scenario_key
        first = second


@pytest.mark.parametrize("spec", [
    {"users": [{"name": "root"}]},
    {"users": [{"name": "a; rm -rf /"}]},
    {"groups": ["$(id)"]},
    {"dirs": [{"path": "/etc/x", "owner": "root", "group": "root", "mode": "0755"}]},
    {"dirs": [{"path": "/srv/../etc", "owner": "root", "group": "root", "mode": "0755"}]},
    {"dirs": [{"path": "/srv/a b", "owner": "root", "group": "root", "mode": "0755"}]},
    {"dirs": [{"path": "/srv/a", "owner": "root", "group": "root", "mode": "u+s"}]},
    {"volumes": {"groups": [{"name": "vg", "disks": ["sda"]}]}},
    {"requires": ["ls; reboot"]},
    {"run": ["id"]},
])
def test_setup_descriptions_cannot_smuggle_commands(spec):
    with pytest.raises(LabdError):
        setup_script(spec, ["disk1"])


def start(user, family="permissions", level=2, mode="independent", **kwargs):
    return services.start(user, mode, family, level, **kwargs)


def test_starting_records_the_attempt_and_one_lab(user, curriculum):
    attempt = start(user)
    assert attempt.status == Status.STARTED and attempt.lab.status == LabEnvironment.Status.RUNNING
    assert attempt.setup_state == Attempt.Setup.SIMULATED and attempt.environment_type == "simulated"
    assert attempt.seed and attempt.skills and attempt.objectives
    exercise = services.exercise_for(attempt)
    assert attempt.lab.setup == {"requires": list(exercise.requires), **exercise.setup}
    with pytest.raises(services.ExerciseError, match="current exercise"):
        start(user, "lvm", 1)


def test_hints_open_in_order_and_the_solution_needs_confirmation(user):
    attempt = start(user)
    with pytest.raises(services.ExerciseError, match="one level"):
        services.request_hint(attempt, 3)
    for level in (1, 2, 3, 4):
        services.request_hint(attempt, level)
    with pytest.raises(services.ExerciseError, match="Confirm"):
        services.request_hint(attempt, 5)
    assert attempt.assistance == "substantial help" and not attempt.solution_viewed
    services.request_hint(attempt, 5, confirmed=True)
    services.request_hint(attempt, 5, confirmed=True)  # repeating records nothing new
    attempt.refresh_from_db()
    assert attempt.solution_viewed and attempt.assistance == "solution viewed"
    assert attempt.status == Status.IN_PROGRESS
    assert list(HintUse.objects.values_list("level", flat=True)) == [1, 2, 3, 4, 5]


def test_the_page_does_not_contain_help_that_was_not_asked_for(auth_client, user):
    attempt = start(user)
    exercise = services.exercise_for(attempt)
    url = reverse("exercises:workspace", args=[attempt.pk])
    page = auth_client.get(url).content.decode()
    hidden = [*exercise.hints, *exercise.reference, *(p.model_answer for p in exercise.prompts),
              exercise.concept.splitlines()[0]]
    for text in hidden:
        assert text not in page and text.replace("'", "&#x27;") not in page
    assert "Show this hint" in page and "solved" not in page
    services.request_hint(attempt, 1)
    assert exercise.hints[0].split(".")[0] in auth_client.get(url).content.decode()


def test_guided_mode_explains_first_and_is_never_independent(auth_client, user):
    attempt = start(user, mode="guided", level=1)
    page = auth_client.get(reverse("exercises:workspace", args=[attempt.pk])).content.decode()
    assert "Worked example" in page and attempt.assistance == "some help"


def test_the_first_recall_answer_stands(user):
    attempt = start(user)
    with pytest.raises(services.ExerciseError, match="sentence"):
        services.answer(attempt, "reach", "no")
    services.answer(attempt, "reach", "A parent directory lacks search permission.")
    services.answer(attempt, "reach", "Something better, after reading the model answer.")
    assert Reflection.objects.get().response.startswith("A parent")
    services.rate(attempt, "reach", 2)
    services.rate(attempt, "reach", 3)
    assert Reflection.objects.get().self_rating == 2


def test_history_survives_reset_end_and_variation(user):
    attempt = start(user)
    services.request_hint(attempt, 1)
    services.reset(user, attempt)
    assert attempt.reset_count == 1 and attempt.is_open and attempt.hint_level == 1
    assert attempt.lab.status == LabEnvironment.Status.RUNNING  # rebuilt and booted, ready to use
    second = services.again(user, attempt, fresh=False)
    attempt.refresh_from_db()
    assert attempt.status == Status.ABANDONED and attempt.lab.status == LabEnvironment.Status.DESTROYED
    assert (second.seed, second.title, second.variation_of) == (attempt.seed, attempt.title, attempt)
    assert second.hint_level == 0
    third = services.again(user, second, fresh=True)
    assert third.title != second.title or third.requirements != second.requirements
    services.end(user, third, done=True)
    assert third.status == Status.UNVERIFIED and third.ended_at
    assert Attempt.objects.count() == 3 and HintUse.objects.count() == 1
    assert not Attempt.objects.filter(status__in=[Status.PASSED, Status.NOT_PASSED]).exists()  # nothing was graded


def test_a_lab_destroyed_elsewhere_closes_the_attempt(user):
    attempt = start(user)
    labs.perform(user, attempt.lab_id, "destroy")
    assert services.open_attempt(user) is None
    attempt.refresh_from_db()
    assert attempt.status == Status.ABANDONED


def test_missing_packages_stop_the_exercise_before_it_starts(user, monkeypatch):
    from apps.labs.providers.base import BaseImage
    from apps.labs.providers.development import DevelopmentProvider

    image = BaseImage(id="bare", label="bare", os_family="x", os_major=10, packages=("sudo 1", "coreutils 1"))
    monkeypatch.setattr(DevelopmentProvider, "is_simulated", False)
    monkeypatch.setattr(DevelopmentProvider, "list_base_images", lambda self: [image])
    with pytest.raises(services.ExerciseError, match="lvm2"):
        start(user, "lvm", 1)
    assert not Attempt.objects.exists() and not LabEnvironment.objects.exists()


def test_nobody_else_can_see_or_change_an_attempt(client, user, other_user):
    attempt = start(user)
    client.force_login(other_user)
    for name, args in [("workspace", [attempt.pk]), ("status", [attempt.pk])]:
        assert client.get(reverse(f"exercises:{name}", args=args)).status_code == 404
    for name, args in [("help", [attempt.pk, "hint"]), ("control", [attempt.pk, "finish"])]:
        assert client.post(reverse(f"exercises:{name}", args=args), {"level": 1}).status_code == 404
    response = client.post(reverse("exercises:study"), {"kind": "terminal", "attempt": attempt.pk},
                           content_type="application/json")
    assert response.json()["active_seconds"] == 0
    attempt.refresh_from_db()
    assert attempt.is_open and attempt.active_seconds == 0


NOW = timezone.make_aware(dt.datetime(2027, 1, 5, 20, 0, 0))


def at(seconds):
    return NOW + dt.timedelta(seconds=seconds)


def test_study_time_is_credited_once_however_many_tabs_report(user):
    assert study.record(user, "terminal", now=at(0)) == 30
    assert study.record(user, "terminal", now=at(0)) == 0  # a second tab, same moment
    assert study.record(user, "reading", now=at(10)) == 10
    assert study.record(user, "terminal", now=at(40)) == 30
    assert study.record(user, "terminal", now=at(3600)) == 30  # a long absence is not study
    assert sum(StudyInterval.objects.values_list("seconds", flat=True)) == 100
    assert study.record(user, "output", now=at(4000)) == 0


def test_study_days_follow_the_jamaica_calendar(user, settings):
    assert settings.TIME_ZONE == "America/Jamaica"
    late = timezone.make_aware(dt.datetime(2027, 1, 5, 23, 59, 50))
    study.record(user, "reading", now=late)
    study.record(user, "reading", now=late + dt.timedelta(seconds=45))  # this credit starts after midnight
    assert StudyInterval.objects.count() == 2
    assert study.seconds_between(user, dt.date(2027, 1, 5), dt.date(2027, 1, 5)) == 30
    assert study.seconds_between(user, dt.date(2027, 1, 6), dt.date(2027, 1, 6)) == 30


def test_a_break_holds_the_machine_but_earns_nothing(auth_client, user):
    attempt = start(user)
    LabEnvironment.objects.update(last_activity_at=timezone.now() - dt.timedelta(minutes=55))
    response = auth_client.post(reverse("exercises:study"), {"break": True, "attempt": attempt.pk,
                                "kind": "reading"}, content_type="application/json")
    assert response.json()["credited"] == 0 and not StudyInterval.objects.exists()
    assert labs.stop_idle() == 0
    LabEnvironment.objects.update(last_activity_at=timezone.now() - dt.timedelta(minutes=65))
    assert labs.stop_idle() == 1


def test_extending_respects_the_lifetime_limit(user):
    attempt = start(user)
    lab = attempt.lab
    ceiling = lab.created_at + dt.timedelta(minutes=720)
    for _ in range(40):
        study.extend(lab, 720)
    assert lab.expires_at == ceiling
    assert study.extend(lab, 720) is False


def test_the_status_reports_the_time_left_and_keep_working_restores_it(auth_client, user):
    attempt = start(user)
    LabEnvironment.objects.update(last_activity_at=timezone.now() - dt.timedelta(minutes=57))
    left = auth_client.get(reverse("exercises:status", args=[attempt.pk])).json()["idle_seconds_left"]
    assert 0 < left <= 180  # under the five minutes at which the workspace warns
    data = auth_client.post(reverse("exercises:control", args=[attempt.pk, "extend"])).json()
    assert data["idle_seconds_left"] > 3500
    assert labs.stop_idle() == 0


def test_the_lab_page_links_to_the_exercise(auth_client, user):
    attempt = start(user)
    body = auth_client.get(reverse("labs:home")).content.decode()
    assert reverse("exercises:workspace", args=[attempt.pk]) in body


def test_every_credited_skill_exists_in_the_curriculum():
    """A misspelt slug would silently award nothing."""
    from pathlib import Path

    latest = sorted(Path(__file__).parents[2].joinpath("curriculum").iterdir())[-1]
    known = "".join(path.read_text() for path in latest.rglob("*.yaml"))
    for family, module in FAMILIES.items():
        for level, scenarios in module.SCENARIOS.items():
            for scenario in scenarios:
                exercise = generate(family, level, scenario, 1)
                for skill in {*exercise.skills, *(s for check in exercise.checks for s in check.skills)}:
                    assert skill in known, (family, scenario, skill)
