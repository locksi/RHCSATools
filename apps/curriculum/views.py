from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.core.states import SkillState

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
    context = {
        "active": "path", "version": version, "groups": groups, "query": query,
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
        "skills": [(skill, states[skill.pk]) for skill in objective.skills.all()],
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
        "gates": MASTERY_GATES,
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
