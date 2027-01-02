"""The visualizers against real guests: what they show must be what the machine holds.

Set RHCSA_SHOTS to keep screenshots. Run on PostgreSQL, as for test_browser_terminal.py.
"""
import pytest
from django.urls import reverse

from apps.exercises import services as exercises
from apps.grading.models import Observation
from apps.labs.providers import get_provider
from apps.labs.providers.base import VMRef

from .test_browser_grading import graded, worker  # noqa: F401
from .test_browser_terminal import browser, connected, server, shot, sign_in, step  # noqa: F401
from .test_exercises_real import Console

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.virtualization, pytest.mark.e2e]


def run_in_guest(lab, *commands):
    console = Console.over(get_provider().open_console(VMRef(str(lab.id), "server"), "tab1"))
    try:
        console.login("root", lab.login_password, timeout=600)
        for command in commands:
            status, output = console.run(command, timeout=600)
            assert status == 0, f"{command}: {output}"
    finally:
        console.close()


def start(page, user, family, level, scenario):
    attempt = exercises.start(user, "independent", family, level, scenario=scenario, seed=7)
    page.goto(reverse("exercises:workspace", args=[attempt.pk]))
    import time

    deadline = time.monotonic() + 900
    while attempt.setup_state == "pending" and time.monotonic() < deadline:
        time.sleep(3)
        attempt.refresh_from_db()
        attempt = exercises.sync(attempt)
    assert attempt.setup_state == "ready", attempt.setup_detail
    page.reload()
    connected(page)
    page.click("#rtab-visual")
    page.get_by_role("button", name="Show the visualization (counts as help)").click()
    return attempt


def look(page, attempt):
    before = attempt.observations.count()
    page.wait_for_timeout(6000)  # the machine may not be looked at more often
    page.get_by_role("button", name="Refresh system state").click()
    import time

    deadline = time.monotonic() + 300
    while attempt.observations.count() == before and time.monotonic() < deadline:
        time.sleep(2)
    page.locator("#visual:not([hx-get])").wait_for()  # the panel polls until the job is over
    page.locator("[data-source]", has_text="Observed at").wait_for()
    return Observation.objects.filter(attempt=attempt).first().facts


def scroll_to_visual(page):
    page.locator("#visual").evaluate("e => e.closest('.ws-scroll').scrollTop = 0")


def test_the_pictures_follow_a_real_machine(browser, server, real_provider, worker, user, curriculum):  # noqa: F811
    page = sign_in(browser, server[0].url, "learner")
    blocked = []
    page.expose_function("reportBlocked", blocked.append)
    page.add_init_script("document.addEventListener('securitypolicyviolation', e => window.reportBlocked("
                         "[e.violatedDirective, e.sourceFile, e.lineNumber, e.target.outerHTML?.slice(0, 300)]))")

    step("LVM: a volume larger than its file system, as observed")
    attempt = start(page, user, "lvm", 3, "xfs-short")
    volume = exercises.exercise_for(attempt).probe
    facts = look(page, attempt)
    storage = facts["storage"]
    assert storage["mounts"] is not None and storage["fstab"], "real mount and fstab facts were not collected"
    assert page.locator(".vwarn", has_text="smaller than its logical volume").count() == 1, volume
    page.click("#ws-expand")
    scroll_to_visual(page)
    shot(page, "06-lvm-mismatch")
    page.locator(".vnode-bad").first.click()
    shot(page, "06b-lvm-component-details")

    step("grow the file system in the guest and look again")
    mount = next(m["target"] for m in storage["mounts"] if m["target"].startswith(("/srv", "/data", "/mnt")))
    run_in_guest(attempt.lab, f"xfs_growfs {mount}")
    look(page, attempt)
    assert page.locator(".vwarn").count() == 0
    scroll_to_visual(page)
    shot(page, "05-lvm-live")
    page.get_by_role("button", name="Before and after").click()
    page.locator("[data-changes] li").first.wait_for()
    assert "Capacity" in page.locator("[data-changes]").inner_text()
    shot(page, "09-before-after")
    page.click("#ws-expand")

    step("submit with a confidence rating")
    page.select_option("#confidence", "4")
    shot(page, "04-confidence-rating")
    text = graded(page, "Submit for grading")
    assert "Passed" in text
    page.click("#rtab-visual")
    page.get_by_role("button", name="After reboot").click()
    page.locator("[data-source]", has_text="after the grading reboot").wait_for()
    exercises.end(user, attempt, done=True)
    import time

    while attempt.lab.__class__.objects.get(pk=attempt.lab_id).status != "destroyed":
        time.sleep(2)

    step("permissions: predicted access beside what the machine itself answered")
    attempt = start(page, user, "permissions", 3, "blocked-parent")
    facts = look(page, attempt)
    assert facts["parents"] and all(chain[0]["path"] == "/" for chain in facts["parents"].values())
    page.click("#ws-expand")
    scroll_to_visual(page)
    shot(page, "07-permissions")
    checked = 0
    for key, actual in list(facts["access"].items()):
        parts = key.split(" ")
        if len(parts) != 4 or parts[3] or actual is None:  # the fourth part names a group left out
            continue
        name, op, target = parts[:3]
        if target not in facts["paths"]:
            continue
        body = page.request.get(reverse("exercises:visual", args=[attempt.pk]),
                                params={"state": "current", "user": name, "op": op, "path": target},
                                headers={"HX-Request": "true"}).text()
        predicted = "allowed" if 'data-verdict="allowed"' in body else "denied"
        assert predicted == ("allowed" if actual else "denied"), (key, body[-1500:])
        assert f"Verified on the machine: {predicted}" in body, key
        checked += 1
    assert checked >= 2
    page.locator(".vask").scroll_into_view_if_needed()
    page.fill("#v-mode", "0755")
    page.press("#v-mode", "Enter")
    page.locator(".vverdict", has_text="Hypothetical").wait_for()
    page.locator(".vverdict").scroll_into_view_if_needed()
    shot(page, "08-effective-permission")
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    connected(page)
    page.click("[data-pane=right]")
    page.click("#rtab-visual")
    page.locator(".vperm").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    shot(page, "14-mobile-workspace")
    assert not page.problems, (page.problems, blocked)
