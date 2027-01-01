"""The workspace in a real browser, on the real ASGI server.

The first group uses the simulated provider. The second uses real labd with a fake
hypervisor, so a "terminal" there only echoes: it tests the browser side, not Linux.
"""
from pathlib import Path

import pytest
from django.urls import reverse

from apps.exercises import services
from apps.exercises.models import Attempt
from tests.conftest import PASSWORD

from ..simulated.conftest import labd, qcow2, real_lab_settings  # noqa: F401 - fixtures
from .asgi import Server
from .conftest import DESKTOP, MOBILE

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]
AXE_SOURCE = Path(__file__).parents[2] / "node_modules" / "axe-core" / "axe.min.js"


@pytest.fixture
def server(settings):
    settings.ALLOWED_HOSTS = ["127.0.0.1"]
    instance = Server().start()
    yield instance
    instance.stop()


@pytest.fixture
def open_page(browser, server, user, curriculum):
    contexts = []

    def make(viewport=DESKTOP):
        context = browser.new_context(viewport=viewport, base_url=server.url, bypass_csp=False)
        contexts.append(context)
        page = context.new_page()
        page.problems = []
        page.on("console", lambda m: m.type in ("error", "warning") and page.problems.append(m.text))
        page.on("pageerror", lambda e: page.problems.append(str(e)))
        page.on("response", lambda r: r.status >= 400 and page.problems.append(f"{r.status} {r.url}"))
        page.goto(reverse("accounts:login"))
        page.fill("#id_username", "learner")
        page.fill("#id_password", PASSWORD)
        page.click("button[type=submit]")
        page.wait_for_url("**/")
        return page

    yield make
    for context in contexts:
        context.close()


def workspace(page, attempt):
    page.goto(reverse("exercises:workspace", args=[attempt.pk]))
    return page


def test_simulated_workspace_hints_checkpoints_and_models(open_page, user):
    attempt = services.start(user, "independent", "permissions", 1)
    page = workspace(open_page(), attempt)
    assert page.locator(".term-empty").is_visible() and page.locator(".xterm").count() == 0
    page.click("[data-do=hint]")
    page.click("#hints button")
    page.locator("#hints li.is-open").wait_for()
    page.click("[data-do=concept]")
    page.locator("#concept .prose").wait_for()
    page.fill("#prediction-text", "Three classes")
    page.click("#prediction button")
    page.locator("#prediction blockquote").wait_for()
    page.get_by_text("Recall checkpoints").click()
    page.fill("#answer-reach", "A parent directory lacks search permission.")
    page.locator("#prompts button", has_text="Submit and compare").first.click()
    page.locator("#prompts", has_text="Model answer").wait_for()
    # the conceptual model: a parent without x blocks access
    rows = page.locator(".pmodel-row")
    for index in range(rows.count()):
        rows.nth(index).locator("[data-f=mode]").fill("640" if index == 0 else "644")
    assert "No search (x) permission" in page.locator(".pmodel-result").inner_text()
    attempt.refresh_from_db()
    assert attempt.hint_level == 1 and attempt.concept_viewed and attempt.prediction == "Three classes"
    assert not page.problems, page.problems


def test_panels_resize_collapse_and_focus_by_keyboard(open_page, user):
    attempt = services.start(user, "independent", "lvm", 2)
    page = workspace(open_page(), attempt)
    center = page.locator(".ws-center")
    before = center.bounding_box()["width"]
    assert before > page.locator(".ws-left").bounding_box()["width"]  # the terminal is the largest part
    page.click("[data-collapse=left]")
    assert center.bounding_box()["width"] > before + 200
    page.click("[data-collapse=left]")
    page.focus("[data-split=left]")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    assert page.locator(".ws-left").bounding_box()["width"] >= 340
    page.click("#ws-focus")
    assert not page.locator(".sidebar").is_visible()
    page.keyboard.press("Escape")
    assert page.locator(".sidebar").is_visible()
    page.locator(".layer", has_text="Volume group").click()
    assert "extents" in page.locator(".layer-explain").inner_text()
    assert not page.problems, page.problems


@pytest.mark.parametrize("viewport", [MOBILE, {"width": 820, "height": 1000}, DESKTOP], 
                         ids=["mobile", "tablet", "desktop"])
def test_workspace_fits_the_screen_and_passes_axe(open_page, user, viewport):
    attempt = services.start(user, "guided", "lvm", 1)
    page = workspace(open_page(viewport), attempt)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "sideways scrolling"
    if viewport["width"] < 960:
        assert page.locator(".ws-center").is_visible() and not page.locator(".ws-left").is_visible()
        page.click("[data-pane=left]")
        assert page.locator(".ws-left").is_visible() and not page.locator(".ws-center").is_visible()
    assert not page.problems, page.problems
    for theme in ("dark", "light"):
        page.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
        page.evaluate(AXE_SOURCE.read_text())  # evaluated, not injected: the page policy stays in force
        violations = page.evaluate("""async () => (await axe.run(document, {resultTypes: ['violations']}))
            .violations.filter(v => ['serious', 'critical'].includes(v.impact))
            .map(v => v.id + ' ' + v.nodes.map(n => n.target).join(' '))""")
        assert violations == [], (theme, violations)


def test_terminal_in_the_browser_connects_types_reconnects_and_is_revoked(open_page, user, real_lab_settings):  # noqa: F811
    attempt = services.start(user, "independent", "permissions", 1)
    host = real_lab_settings.host
    page = workspace(open_page(), attempt)
    badge = page.locator("#ws-connection")
    page.locator("#ws-connection[data-state=connected]").wait_for()
    rows = page.locator("#screen-serial .xterm-rows")
    rows.get_by_text("fake console").wait_for()
    assert page.evaluate("getComputedStyle(document.querySelector('.xterm-rows')).fontFamily").startswith('"JetBrains')
    page.locator("#screen-serial .xterm").click()
    page.keyboard.type("typed-in-browser")
    rows.get_by_text("typed-in-browser").wait_for()
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+d")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(300)
    assert host.consoles[0][2].written.endswith(b"\x03\x04\x1a")
    page.set_viewport_size({"width": 1100, "height": 700})
    page.wait_for_timeout(1500)
    assert len({line for _, line in host.channel_lines if line.startswith("resize ttyS0")}) >= 2
    # terminal output must not be able to set the clipboard or navigate
    host.consoles[0][2].pending.append(b"\x1b]52;c;aGFja2Vk\x07\x1b]8;;http://evil.example\x07link\x1b]8;;\x07\r\n")
    rows.get_by_text("link").click(force=True)  # xterm handles clicks on a layer above the text
    assert page.url.endswith(f"/exercises/{attempt.pk}/") and len(page.context.pages) == 1
    page.reload()
    page.locator("#ws-connection[data-state=connected]").wait_for()
    rows.get_by_text("typed-in-browser").wait_for()  # recent screen recovered
    assert not page.problems, page.problems  # in particular: no content security policy violations
    second = workspace(page.context.new_page(), attempt)
    second.locator("#ws-connection[data-state=connected]").wait_for()
    page.locator("#term-overlay", has_text="another window").wait_for()
    page.click("#term-overlay [data-do=reconnect]")
    page.locator("#ws-connection[data-state=connected]").wait_for()
    page.click("#tab-tab1")
    page.locator("#screen-tab1 .xterm-rows").get_by_text("fake console").wait_for()
    second.on("dialog", lambda d: d.accept())
    second.get_by_text("More", exact=True).click()  # ending moved into the "More" menu in 1E
    second.get_by_role("button", name="End exercise").click()
    second.wait_for_url("**/exercises/")
    page.wait_for_function("document.querySelector('#ws-connection').dataset.state !== 'connected'")
    assert "destroyed" in page.locator("#term-overlay").inner_text() or "lab" in badge.inner_text()
    assert Attempt.objects.get().status == Attempt.Status.ABANDONED
