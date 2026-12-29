import os
from pathlib import Path

import pytest
from django.urls import reverse

from tests.conftest import PASSWORD

os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")
sync_api = pytest.importorskip("playwright.sync_api")

SYSTEM_CHROMIUM = "/opt/pw-browsers/chromium"
DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}


@pytest.fixture(scope="session")
def browser():
    path = os.environ.get("RHCSA_CHROMIUM") or (SYSTEM_CHROMIUM if Path(SYSTEM_CHROMIUM).exists() else None)
    with sync_api.sync_playwright() as playwright:
        try:
            instance = playwright.chromium.launch(executable_path=path)
        except sync_api.Error as exc:
            pytest.skip(f"No Chromium: {str(exc).splitlines()[0]}")
        yield instance
        instance.close()


@pytest.fixture
def make_page(browser, live_server, user, curriculum):
    """A signed-in page that records console errors, page errors and failed requests."""
    contexts = []

    def make(viewport=DESKTOP, **options):
        context = browser.new_context(viewport=viewport, base_url=live_server.url, **options)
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
