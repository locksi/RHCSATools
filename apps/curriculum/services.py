"""Curriculum import and graph queries."""
import datetime as dt
import hashlib
import json

from django.db import transaction

from apps.core.states import SkillState, resolve_state

from . import data
from .models import (
    Category,
    CurriculumVersion,
    ExaminationObjective,
    Skill,
    SkillPrerequisite,
)


class CurriculumError(Exception):
    pass


@transaction.atomic
def import_curriculum(curriculum=None, skills=None, activate=True):
    """Import a curriculum once. Returns (version, created).

    Re-importing identical content is a no-op. Different content under an existing
    version name is refused, so recorded history can never change meaning.
    """
    if curriculum is None:
        curriculum, skills = data.load()
    errors = data.validate(curriculum, skills)
    if errors:
        raise CurriculumError("; ".join(errors))
    digest = hashlib.sha256(json.dumps([curriculum, skills], sort_keys=True, default=str).encode()).hexdigest()
    slug = curriculum["curriculum_version"]
    existing = CurriculumVersion.objects.filter(slug=slug).first()
    if existing:
        if existing.content_hash != digest:
            raise CurriculumError(
                f"Version {slug} is already imported with different content. "
                "Give the changed files a new curriculum_version.")
        if activate and not existing.is_active:
            _activate(existing)
        return existing, False

    version = CurriculumVersion.objects.create(
        slug=slug, exam_code=curriculum["exam_code"], rhel_major=curriculum["rhel_major"],
        source_url=curriculum["source_url"],
        verified_on=dt.date.fromisoformat(curriculum["verified_on"]),
        persistence_statement=curriculum["persistence_statement"], content_hash=digest)

    objectives = {}
    for category_order, entry in enumerate(curriculum["categories"]):
        category = Category.objects.create(
            version=version, code=entry["code"], title=entry["title"], order=category_order)
        for order, item in enumerate(entry["objectives"]):
            objectives[item["id"]] = ExaminationObjective.objects.create(
                category=category, code=item["id"], text=item["text"], order=order)

    depth = data.depth_by_skill(skills)
    created = {}
    for order, item in enumerate(skills):
        skill = Skill.objects.create(
            version=version, slug=item["id"], title=item["title"], evidence=item["evidence"],
            order=order, depth=depth[item["id"]])
        skill.objectives.set([objectives[code] for code in item["objectives"]])
        created[item["id"]] = skill
    SkillPrerequisite.objects.bulk_create(
        SkillPrerequisite(skill=created[item["id"]], requires=created[required])
        for item in skills for required in item["requires"])
    if activate:
        _activate(version)
    return version, True


def _activate(version):
    CurriculumVersion.objects.filter(is_active=True).update(is_active=False)
    version.is_active = True
    version.save(update_fields=["is_active"])


def active_version():
    return CurriculumVersion.objects.filter(is_active=True).first()


def skill_states(version):
    """State of every skill. No evidence is recorded yet, so nothing is above locked or unassessed."""
    skills = list(Skill.objects.filter(version=version).prefetch_related("requirement_links"))
    states = {}
    for skill in skills:  # ordered by depth, so prerequisites come first
        states[skill.pk] = resolve_state(
            SkillState.NOT_ASSESSED, [states[link.requires_id] for link in skill.requirement_links.all()])
    return states


def learning_path(version, limit=None):
    """Skills in a valid study order: prerequisite depth, then curriculum order."""
    queryset = Skill.objects.filter(version=version).prefetch_related("objectives__category")
    return list(queryset[:limit] if limit else queryset)


def graph_data(version):
    states = skill_states(version)
    skills = Skill.objects.filter(version=version).prefetch_related(
        "objectives__category", "requirement_links")
    nodes, edges = [], []
    for skill in skills:
        category = min((o.category for o in skill.objectives.all()), key=lambda c: c.order)
        state = states[skill.pk]
        nodes.append({
            "id": skill.pk, "slug": skill.slug, "title": skill.title, "depth": skill.depth,
            "category": category.code, "categoryOrder": category.order, "order": skill.order,
            "state": state.value, "stateLabel": state.label,
        })
        edges += [{"source": link.requires_id, "target": skill.pk} for link in skill.requirement_links.all()]
    return {"nodes": nodes, "edges": edges}
