import re
from pathlib import Path

import pytest
from django.urls import reverse
from playwright.sync_api import expect

from apps.core.navigation import NAV
from apps.curriculum import data

from .conftest import DESKTOP, MOBILE

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

AXE = Path(__file__).resolve().parents[2] / "node_modules" / "axe-core" / "axe.min.js"


def pages():
    fixed = [reverse(item[3]) for item in NAV]
    return fixed + [
        reverse("curriculum:objective", args=["ST-05"]),
        reverse("curriculum:skill", args=["fs.grow"]),
        reverse("labs:host"), reverse("labs:platform"), reverse("accounts:profile"), reverse("accounts:password"),
        reverse("analytics:coverage"),
    ]


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


@pytest.mark.parametrize("viewport", [DESKTOP, MOBILE], ids=["desktop", "mobile"])
def test_pages_load_cleanly_without_sideways_scrolling(make_page, viewport):
    page = make_page(viewport)
    for url in pages():
        page.goto(url)
        page.wait_for_load_state("networkidle")
        assert overflow(page) <= 0, url
    assert page.problems == []


@pytest.mark.skipif(not AXE.exists(), reason="run `npm install` for axe-core")
@pytest.mark.parametrize("theme", ["dark", "light"])
def test_accessibility(make_page, theme):
    page = make_page(bypass_csp=True)  # only so the scanner can be injected
    page.context.add_cookies([{"name": "theme", "value": theme, "url": page.url}])
    page.evaluate("""async (theme) => {
        const body = new FormData(document.querySelector('#theme-form'));
        body.set('theme', theme);
        await fetch('/account/theme/', {method: 'POST', body, headers: {'X-Requested-With': 'fetch'}});
    }""", theme)
    failures = []
    for url in pages():
        page.goto(url)
        page.wait_for_load_state("networkidle")
        assert page.get_attribute("html", "data-theme") == theme
        page.add_script_tag(path=str(AXE))
        result = page.evaluate("async () => (await axe.run(document, {resultTypes: ['violations']})).violations")
        failures += [f"{url} {v['id']}: {v['nodes'][0]['html'][:100]}" for v in result]
    assert failures == []


def test_theme_toggle_persists(make_page):
    page = make_page()
    assert page.get_attribute("html", "data-theme") == "dark"
    with page.expect_response("**/account/theme/"):
        page.click("button[data-action=theme]")
    assert page.get_attribute("html", "data-theme") == "light"
    page.reload()
    assert page.get_attribute("html", "data-theme") == "light"


def test_navigation_collapses_and_stays_collapsed(make_page):
    page = make_page()
    wide = page.locator(".sidebar").bounding_box()["width"]
    page.click("button[data-action=collapse]")
    page.reload()
    expect(page.locator(".sidebar")).to_have_css("width", "68px")
    assert wide > 200
    assert page.get_by_role("link", name="Learning Path").is_visible()


def test_mobile_drawer(make_page):
    page = make_page(MOBILE)
    link = page.locator(".nav").get_by_role("link", name="Learning Path")
    assert not link.is_visible()
    page.click("button.menu-button")
    link.wait_for(state="visible")
    page.keyboard.press("Escape")
    link.wait_for(state="hidden")


def test_start_session_is_the_primary_action(make_page):
    page = make_page(MOBILE)
    button = page.get_by_role("link", name="Start today's session")
    box = button.bounding_box()
    assert box["y"] + box["height"] < MOBILE["height"]
    button.click()
    assert page.url.endswith(reverse("analytics:today"))


def test_live_search(make_page):
    page = make_page()
    page.goto(reverse("curriculum:browser"))
    page.fill("#q", "autofs")
    expect(page.locator("#results")).not_to_contain_text("ET-01")
    assert page.locator("#results").get_by_text("FS-03").is_visible()
    assert "q=autofs" in page.url
    assert page.problems == []


def test_knowledge_map(make_page):
    page = make_page()
    page.goto(reverse("curriculum:map"))
    page.wait_for_selector("#map[data-ready=true] canvas", state="attached")
    expect(page.get_by_role("button", name="Focused skill")).to_have_attribute("aria-pressed", "true")
    page.select_option("#map-skill", label="Grow the XFS or ext4 file system to match its volume")
    panel = page.locator("#map-panel")
    status = page.locator("#map-status")
    expect(status).to_contain_text("Showing 1 of")
    page.get_by_role("button", name="More prerequisites").click()
    expect(status).to_contain_text("Showing 2 of")
    page.get_by_role("button", name="Full screen").click()
    expect(page.locator("#map-shell")).to_have_class(re.compile("map-full"))
    page.keyboard.press("Escape")
    expect(page.locator("#map-shell")).not_to_have_class(re.compile("map-full"))
    panel.get_by_role("link", name="Open skill page").click()
    assert page.url.endswith(reverse("curriculum:skill", args=["fs.grow"]))
    assert page.problems == []


@pytest.mark.parametrize("viewport", [DESKTOP, MOBILE], ids=["desktop", "mobile"])
def test_knowledge_map_views(make_page, viewport):
    page = make_page(viewport)
    page.goto(reverse("curriculum:map"))
    page.wait_for_selector("#map[data-ready=true] canvas", state="attached")
    for name in ("Category", "Overview", "List"):
        page.get_by_role("button", name=name, exact=True).click()
        assert overflow(page) <= 0, name
    assert page.locator("#map-list").is_visible()
    assert page.locator("#map-list a").count() == len(data.load()[1])
    assert page.problems == []


def test_lab_lifecycle_in_the_browser(make_page):
    page = make_page()
    page.goto(reverse("labs:home"))
    page.get_by_role("button", name="Start lab").first.click()
    status = page.get_by_test_id("lab-status")
    assert status.inner_text() == "Running"
    page.get_by_role("button", name="Power off").click()
    assert status.inner_text() == "Stopped"
    page.get_by_role("button", name="Start", exact=True).click()
    assert status.inner_text() == "Running"
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.get_by_role("button", name="End lab").click()
    assert status.inner_text() == "Running"
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="End lab").click()
    page.get_by_text(re.compile("Lab ended")).wait_for()
    assert page.problems == []
