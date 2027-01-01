"""Curriculum import and graph queries."""
import datetime as dt
import hashlib
import json

from django.db import transaction

from apps.core.states import SATISFIES_PREREQUISITE, SkillState, prerequisites_met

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
        persistence_statement=curriculum["persistence_statement"], content_hash=digest,
        details={k: curriculum[k] for k in ("retrieved_at", "changes", "exam") if k in curriculum})

    objectives = {}
    for category_order, entry in enumerate(curriculum["categories"]):
        category = Category.objects.create(
            version=version, code=entry["code"], title=entry["title"], order=category_order)
        for order, item in enumerate(entry["objectives"]):
            objectives[item["id"]] = ExaminationObjective.objects.create(
                category=category, code=item["id"], text=item["text"], order=order,
                environment=item.get("env", ""), verification=item.get("verify", ""))

    depth = data.depth_by_skill(skills)
    created = {}
    for order, item in enumerate(skills):
        skill = Skill.objects.create(
            version=version, slug=item["id"], title=item["title"], evidence=item["evidence"],
            order=order, depth=depth[item["id"]], kind=item.get("kind", Skill.Kind.OFFICIAL),
            area=item.get("area", ""))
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


def skill_states(version, user=None):
    """State of every skill, from this learner's graded evidence."""
    if user is not None:
        from apps.grading import evidence  # grading builds on the curriculum, not the other way round
        return evidence.skill_states(user, version)
    return {pk: SkillState.NOT_ASSESSED for pk in
            Skill.objects.filter(version=version).values_list("pk", flat=True)}


def recommended_skills(version, limit=1, states=None):
    """What to study next: in path order, not yet demonstrated, with its prerequisites met.

    This only advises. Every skill stays open.
    """
    states = states or skill_states(version)
    found = []
    for skill in Skill.objects.filter(version=version).prefetch_related("requirement_links"):
        if states[skill.pk] in SATISFIES_PREREQUISITE:
            continue
        if prerequisites_met([states[link.requires_id] for link in skill.requirement_links.all()]):
            found.append(skill)
            if len(found) == limit:
                break
    return found


def learning_path(version, limit=None):
    """Skills in a valid study order: prerequisite depth, then curriculum order."""
    queryset = Skill.objects.filter(version=version).prefetch_related("objectives__category")
    return list(queryset[:limit] if limit else queryset)


def graph_data(version, user=None):
    states = skill_states(version, user)
    skills = Skill.objects.filter(version=version).prefetch_related(
        "objectives__category", "requirement_links")
    suggested = recommended_skills(version, states=states)
    areas = {c.code: c for c in version.categories.all()}
    nodes, edges = [], []
    for skill in skills:
        category = min((o.category for o in skill.objectives.all()), key=lambda c: c.order,
                       default=areas.get(skill.area))
        state = states[skill.pk]
        nodes.append({
            "id": skill.pk, "slug": skill.slug, "title": skill.title, "depth": skill.depth,
            "category": category.code, "categoryOrder": category.order, "order": skill.order,
            "state": state.value, "stateLabel": state.label, "kind": skill.kind,
        })
        edges += [{"source": link.requires_id, "target": skill.pk} for link in skill.requirement_links.all()]
    categories = [{"code": c.code, "title": c.title, "order": c.order} for c in areas.values()]
    return {"nodes": nodes, "edges": edges, "categories": categories,
            "recommended": suggested[0].pk if suggested else None}
