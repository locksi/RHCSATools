import pytest
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.core.navigation import NAV, PLANNED

pytestmark = pytest.mark.django_db

PUBLIC = {"accounts:login", "core:health"}


def all_urls(resolver=None, namespace=""):
    for entry in (resolver or get_resolver()).url_patterns:
        if isinstance(entry, URLResolver):
            yield from all_urls(entry, entry.namespace or namespace)
        elif isinstance(entry, URLPattern):
            yield f"{namespace}:{entry.name}", entry


SAMPLE_ARGS = {
    "curriculum:objective": ["ET-01"], "curriculum:skill": ["shell.syntax"],
    "accounts:delete_qualification": [1],
    "labs:action": ["00000000-0000-0000-0000-000000000000", "start"],
    "labs:cancel_job": ["00000000-0000-0000-0000-000000000000"],
    "labs:retry_job": ["00000000-0000-0000-0000-000000000000"],
    "exercises:workspace": [1], "exercises:status": [1],
    "exercises:help": [1, "hint"], "exercises:visual": [1], "exercises:observe": [1], "exercises:control": [1, "reset"],
    "grading:submit": [1], "grading:cancel": [1], "grading:recover": [1],
    "grading:explain": [1, 1], "grading:cause": [1],
    "academy:lesson": ["swap-space"], "academy:update": ["swap-space"],
    "academy:command": ["ls"], "academy:mark": ["ls"],
    "exercises:exam_result": [1], "exercises:exam_time": [1], "exercises:exam_mark": [1], "exercises:exam_rate": [1],
}


@pytest.mark.parametrize("name", sorted(n for n, _ in all_urls() if n not in PUBLIC))
def test_every_page_requires_login(client, name):
    response = client.get(reverse(name, args=SAMPLE_ARGS.get(name, [])))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))


@pytest.mark.parametrize("url_name", [item[3] for item in NAV])
def test_navigation_pages_render(auth_client, curriculum, url_name):
    assert auth_client.get(reverse(url_name)).status_code == 200


def test_health_is_public(client):
    assert client.get(reverse("core:health")).json() == {"status": "ok"}


def test_security_headers(client):
    response = client.get(reverse("accounts:login"))
    assert "script-src 'self'" in response["Content-Security-Policy"]
    assert "unsafe" not in response["Content-Security-Policy"]
    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"


def test_csrf_is_enforced(user):
    from django.test import Client
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(user)
    assert strict.post(reverse("labs:create"), {"profile": "single"}).status_code == 403


def test_dashboard_shows_no_invented_progress(auth_client, curriculum):
    body = auth_client.get(reverse("analytics:dashboard")).content.decode()
    assert "Start today's session" in body
    assert "Insufficient evidence" in body
    assert "0<small> / 62</small>" in body
    assert "labs are simulated" in body


def test_dashboard_before_import(auth_client):
    body = auth_client.get(reverse("analytics:dashboard")).content.decode()
    assert "has not been imported" in body


def test_all_objectives_and_skills_are_reachable(auth_client, curriculum):
    browser = auth_client.get(reverse("curriculum:browser")).content.decode()
    for objective in (o for c in curriculum.categories.all() for o in c.objectives.all()):
        url = reverse("curriculum:objective", args=[objective.code])
        assert url in browser
        assert auth_client.get(url).status_code == 200
    for skill in curriculum.skills.all():
        url = reverse("curriculum:skill", args=[skill.slug])
        assert url in browser
        assert auth_client.get(url).status_code == 200


def test_search_returns_a_fragment_to_htmx(auth_client, curriculum):
    response = auth_client.get(reverse("curriculum:browser"), {"q": "autofs"},
                               headers={"HX-Request": "true"})
    body = response.content.decode()
    assert "<html" not in body and "FS-03" in body and "ET-01" not in body


def test_search_with_no_match(auth_client, curriculum):
    body = auth_client.get(reverse("curriculum:browser"), {"q": "zzzz"}).content.decode()
    assert "No objective matches" in body


def test_unknown_skill_is_404(auth_client, curriculum):
    assert auth_client.get(reverse("curriculum:skill", args=["nope"])).status_code == 404


@pytest.mark.parametrize("value, shown", [("45", "45 minutes"), ("9999", "120 minutes"), ("x", "minutes")])
def test_today_clamps_the_session_length(auth_client, curriculum, value, shown):
    response = auth_client.get(reverse("analytics:today"), {"minutes": value})
    assert response.status_code == 200
    if value != "x":
        assert shown in response.content.decode()


def test_planned_sections_say_so(auth_client):
    for section in PLANNED:
        assert b"Not built yet" in auth_client.get(reverse(f"core:{section}")).content


def test_learner_pages_do_not_mention_milestones(auth_client, curriculum):
    pages = [reverse(item[3]) for item in NAV] + [reverse("curriculum:skill", args=["fs.grow"]),
                                                  reverse("labs:platform")]
    for url in pages:
        assert "Milestone" not in auth_client.get(url).content.decode(), url


def test_roadmap_references_show_in_development(auth_client, settings):
    settings.RHCSA_SHOW_ROADMAP = True
    assert "Milestone" in auth_client.get(reverse("core:challenges")).content.decode()


def test_skill_names_are_primary_and_nothing_is_locked(auth_client, curriculum):
    body = auth_client.get(reverse("curriculum:skill", args=["fs.grow"])).content.decode()
    assert "Grow the XFS or ext4 file system" in body and "Prerequisite required" not in body
    assert "never lock a skill" in body and "Free practice lab" in body
