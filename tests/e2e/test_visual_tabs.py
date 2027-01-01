"""The picture tab in a real browser: consent, looking, keyboard use and accessibility, on recorded guest facts."""
import json
from pathlib import Path

import pytest
from django.urls import reverse

from apps.exercises import services
from apps.grading import observe

from ..simulated.conftest import labd, qcow2, real_lab_settings  # noqa: F401
from .test_workspace import AXE_SOURCE, open_page, server, workspace  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize("family,scenario", [("lvm", "xfs-short"), ("permissions", "team-file")])
def test_visual_tab(open_page, user, real_lab_settings, family, scenario):  # noqa: F811
    data = json.loads(Path(f"tests/fixtures/facts/{family}-{scenario}.json").read_text())
    real_lab_settings.host.facts = lambda boot: data["baseline"]
    attempt = services.start(user, "independent", family, data["level"], scenario=scenario, seed=data["seed"])
    page = workspace(open_page(), attempt)
    page.click("#rtab-visual")
    page.get_by_role("button", name="Show the picture (counts as help)").click()
    page.get_by_role("button", name="Look at the machine").click()
    page.locator("[data-source]", has_text="Observed at").wait_for()
    page.click("#ws-expand")
    if family == "lvm":
        node = page.locator(".vnode").first
        node.focus()
        page.keyboard.press("Enter")
        assert page.locator(".vinfo[open]").count() == 1
    else:
        page.fill("#v-mode", "0750")
        page.press("#v-mode", "Enter")
        page.locator(".vverdict", has_text="Hypothetical").wait_for()
    page.get_by_role("button", name="Before and after").click()
    page.locator("[data-changes]").wait_for()
    page.get_by_role("button", name="Latest").click()
    page.locator("[data-source]", has_text="Observed at").wait_for()
    for theme in ("dark", "light"):
        page.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
        page.evaluate(AXE_SOURCE.read_text())
        violations = page.evaluate("""async () => (await axe.run(document, {resultTypes: ['violations']}))
            .violations.filter(v => ['serious', 'critical'].includes(v.impact))
            .map(v => v.id + ' ' + v.nodes.map(n => n.target).join(' '))""")
        assert violations == [], (theme, violations)
    assert not page.problems, page.problems
