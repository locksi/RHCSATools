from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.academy import content
from apps.core.states import SkillState
from apps.exercises import coverage
from apps.exercises.models import Note
from apps.grading import evidence
from apps.grading.models import Evidence, Mistake

from .data import ENVIRONMENTS
from .models import ExaminationObjective, Skill
from .services import active_version, graph_data, recommended_skills, skill_states

# Mirrors the gates in docs/learning-design.md, computed in apps/grading/evidence.py.
MASTERY_GATES = [
    "At least 5 independent successes",
    "Across at least 3 problem families",
    "On at least 3 different days",
    "At least 90% accuracy over recent unhinted attempts",
    "An independent success after a gap of 7 days or more",
    "Success on an unfamiliar transfer problem",
    "Reboot verification, where the skill has persistent state",
    "No unresolved critical misconception",
]


def _gate_status(user, skill):
    """Each mastery gate with whether this learner's evidence meets it."""
    rows = list(Evidence.objects.filter(user=user, skill=skill.slug))
    critical = any(skill.slug in m.skills for m in Mistake.objects.filter(user=user, critical=True).exclude(
        status=Mistake.Status.RESOLVED))
    met = evidence.gates(rows, critical, "reboot" in skill.evidence)
    met["G8"] = met["G8"] and bool(rows)  # nothing is "met" before there is any evidence
    return list(zip(MASTERY_GATES, met.values(), strict=True))


@require_GET
def browser(request):
    version = active_version()
    query = request.GET.get("q", "").strip()[:100]
    category = request.GET.get("category", "")
    groups = []
    if version:
        for entry in version.categories.all():
            if category and entry.code != category:
                continue
            objectives = entry.objectives.prefetch_related("skills")
            if query:
                objectives = objectives.filter(
                    Q(text__icontains=query) | Q(code__icontains=query)
                    | Q(skills__title__icontains=query) | Q(skills__slug__icontains=query)).distinct()
            if objectives:
                groups.append((entry, list(objectives)))
    beyond = Skill.objects.none()
    if version:
        beyond = version.skills.filter(kind=Skill.Kind.PROFESSIONAL).order_by("order")
        beyond = beyond.filter(area=category) if category else beyond
        beyond = beyond.filter(title__icontains=query) if query else beyond
    context = {
        "active": "path", "version": version, "groups": groups, "query": query, "beyond": beyond,
        "selected": category, "result_count": sum(len(items) for _, items in groups),
    }
    partial = request.headers.get("HX-Request") == "true"
    return render(request, "curriculum/_results.html" if partial else "curriculum/browser.html", context)


@require_GET
def objective_detail(request, code):
    objective = get_object_or_404(
        ExaminationObjective.objects.select_related("category"),
        code=code, category__version__is_active=True)
    states = skill_states(objective.category.version, request.user)
    return render(request, "curriculum/objective.html", {
        "active": "path", "objective": objective,
        "environment": ENVIRONMENTS.get(objective.environment, ""),
        "skills": [(skill, states[skill.pk], len(coverage.scenarios_for(skill.slug)))
                   for skill in objective.skills.all()],
        "lessons": list({x["id"]: x for skill in objective.skills.all()
                         for x in content.for_skill(skill.slug)}.values()),
    })


@require_GET
def skill_detail(request, slug):
    skill = get_object_or_404(Skill, slug=slug, version__is_active=True)
    states = skill_states(skill.version, request.user)
    return render(request, "curriculum/skill.html", {
        "active": "path", "skill": skill, "state": states[skill.pk],
        "objectives": skill.objectives.select_related("category"),
        "prerequisites": [(s, states[s.pk]) for s in skill.prerequisites.all()],
        "dependents": [(s, states[s.pk]) for s in skill.dependents.all()],
        "gates": _gate_status(request.user, skill), "coverage": coverage.scenarios_for(skill.slug),
        "lessons": content.for_skill(skill.slug),
        "note": Note.objects.filter(user=request.user, kind=Note.Kind.SKILL, key=skill.slug).first(),
        "lab_template": "storage" if any(
            o.category.title.lower().find("storage") >= 0 or o.category.title.lower().find("file system") >= 0
            for o in skill.objectives.select_related("category")) else "single",
        "recommended": skill in recommended_skills(skill.version, states=states),
    })


@require_GET
def knowledge_map(request):
    version = active_version()
    empty = {"nodes": [], "edges": [], "categories": [], "recommended": None}
    graph = graph_data(version, request.user) if version else empty
    titles = {n["id"]: n["title"] for n in graph["nodes"]}
    before = {}
    for edge in graph["edges"]:
        before.setdefault(edge["target"], []).append(titles[edge["source"]])
    listing = [(c, [(n, before.get(n["id"], [])) for n in graph["nodes"] if n["category"] == c["code"]])
               for c in graph["categories"]]
    return render(request, "curriculum/map.html", {
        "active": "map", "version": version, "graph": graph, "listing": listing,
        "states": SkillState.choices,
        "skills": sorted(graph["nodes"], key=lambda n: n["title"].lower()),
    })
