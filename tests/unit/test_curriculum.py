import copy

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction

from apps.core.states import SATISFIES_PREREQUISITE, SkillState, prerequisites_met
from apps.curriculum import data
from apps.curriculum.models import CurriculumVersion, ExaminationObjective, Skill, SkillPrerequisite
from apps.curriculum.services import (
    CurriculumError,
    graph_data,
    import_curriculum,
    learning_path,
    recommended_skills,
    skill_states,
)

pytestmark = pytest.mark.django_db


def test_import_matches_the_files(curriculum):
    source, skills = data.load()
    expected = {o["id"]: o["text"] for c in source["categories"] for o in c["objectives"]}
    assert dict(ExaminationObjective.objects.values_list("code", "text")) == expected
    assert set(Skill.objects.values_list("slug", flat=True)) == {s["id"] for s in skills}
    assert SkillPrerequisite.objects.count() == sum(len(s["requires"]) for s in skills)
    assert all(objective.skills.exists() for objective in ExaminationObjective.objects.all())


def test_reimport_is_a_no_op(curriculum):
    again, created = import_curriculum()
    assert (again.pk, created) == (curriculum.pk, False)


def test_changed_content_under_the_same_version_is_refused(curriculum):
    source, skills = data.load()
    skills[0]["title"] = "Something else"
    with pytest.raises(CurriculumError, match="different content"):
        import_curriculum(source, skills)


def test_new_version_keeps_the_old_one(curriculum):
    source, skills = data.load()
    source["curriculum_version"] = "ex200-next"
    newer, _ = import_curriculum(source, skills)
    curriculum.refresh_from_db()
    assert newer.is_active and not curriculum.is_active
    assert Skill.objects.filter(version=curriculum).count() == len(skills)


def test_invalid_data_imports_nothing():
    source, skills = data.load()
    broken = copy.deepcopy(skills)
    broken[0]["requires"] = [broken[1]["id"]]
    with pytest.raises(CurriculumError, match="cycle"):
        import_curriculum(source, broken)
    assert not CurriculumVersion.objects.exists()


def test_only_one_active_version(curriculum):
    with pytest.raises(IntegrityError), transaction.atomic():
        CurriculumVersion.objects.create(
            slug="x", exam_code="EX200", rhel_major=10, source_url="https://example.com",
            verified_on="2026-01-01", persistence_statement="", content_hash="x", is_active=True)


def test_self_prerequisite_is_rejected_by_the_database(curriculum):
    skill = Skill.objects.first()
    with pytest.raises(IntegrityError), transaction.atomic():
        SkillPrerequisite.objects.create(skill=skill, requires=skill)


def test_learning_path_never_lists_a_skill_before_its_prerequisite(curriculum):
    seen = set()
    for skill in learning_path(curriculum):
        assert {p.slug for p in skill.prerequisites.all()} <= seen
        seen.add(skill.slug)


def test_nothing_is_locked_and_nothing_is_awarded(curriculum):
    assert set(skill_states(curriculum).values()) == {SkillState.NOT_ASSESSED}


def test_recommendations_respect_prerequisites(curriculum):
    suggested = recommended_skills(curriculum, limit=5)
    assert suggested and all(not skill.prerequisites.exists() for skill in suggested)


def test_demonstrated_skills_move_the_recommendation_on_without_awarding_others(curriculum):
    states = skill_states(curriculum)
    advanced = Skill.objects.filter(version=curriculum).order_by("-depth").first()
    states[advanced.pk] = SkillState.INDEPENDENT  # challenged out of order
    assert advanced not in recommended_skills(curriculum, limit=200, states=states)
    assert all(states[s.pk] == SkillState.NOT_ASSESSED for s in advanced.prerequisites.all())


def test_graph_data(curriculum):
    graph = graph_data(curriculum)
    ids = {n["id"] for n in graph["nodes"]}
    assert len(ids) == 97
    assert all(e["source"] in ids and e["target"] in ids for e in graph["edges"])


@pytest.mark.parametrize("state", list(SkillState))
def test_prerequisite_rule(state):
    assert prerequisites_met([state]) == (state in SATISFIES_PREREQUISITE)


def test_practising_does_not_unlock_and_independent_does():
    assert SkillState.PRACTISING not in SATISFIES_PREREQUISITE
    assert SkillState.INDEPENDENT in SATISFIES_PREREQUISITE


def test_import_command(capsys):
    call_command("import_curriculum")
    call_command("import_curriculum")
    out = capsys.readouterr().out
    assert "Imported" in out and "Already imported" in out
