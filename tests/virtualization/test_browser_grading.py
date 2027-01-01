"""Grading through the browser with a real guest and a real background worker.

Submit, read the feedback, correct, resubmit, and verify persistence across a reboot.
Set RHCSA_SHOTS to keep screenshots. Run on PostgreSQL, as for test_browser_terminal.py.
"""
import re
import threading
import time

import pytest
from django.db import connection
from django.urls import reverse

from apps.exercises import services as exercises
from apps.exercises.models import Attempt
from apps.grading.models import Evidence, Mistake
from apps.labs import jobs

from .test_browser_terminal import (  # noqa: F401  (fixtures)
    SHOTS,
    Terminal,
    browser,
    connected,
    server,
    shot,
    sign_in,
    step,
)

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.virtualization, pytest.mark.e2e]


@pytest.fixture
def worker(settings):
    """What `manage.py run_lab_worker` does, in a thread of the test."""
    settings.RHCSA_JOBS_INLINE = False
    stop = threading.Event()

    def work():
        while not stop.wait(0.5):
            job = jobs.claim("e2e-worker")
            if job:
                jobs.execute(job)
        connection.close()

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    yield
    stop.set()
    thread.join(60)


def root_shell(term, password):
    term.login(password)
    term.type("sudo -i")
    term.wait(r"\[sudo\] password|# ", 90)
    if "password for" in term.screen():
        term.type(password)
    term.wait(r"# ", 90)


def run_all(term, commands):
    for number, command in enumerate(commands):
        term.run(f"{command.removeprefix('sudo ')}; echo step-$(({number}))-status=$?",
                 rf"step-{number}-status=0", 600)


def start_exercise(page, family, level, user):
    page.goto(reverse("exercises:catalogue"))
    page.select_option(f"#level-{family}", str(level))
    page.get_by_role("button", name=re.compile("Start " + {"permissions": "file", "lvm": "logical"}[family])).click()
    page.wait_for_url(re.compile(r"/exercises/\d+/$"))
    attempt = Attempt.objects.filter(user=user).order_by("-pk").first()
    deadline = time.monotonic() + 900
    while attempt.setup_state == "pending" and time.monotonic() < deadline:
        time.sleep(3)
        attempt = exercises.sync(Attempt.objects.select_related("lab").get(pk=attempt.pk))
    assert attempt.setup_state == "ready", attempt.setup_detail
    page.reload()
    connected(page)
    return attempt, exercises.exercise_for(attempt)


def graded(page, button, during=None):
    """Press it, wait for the worker to finish and for the page to show the result."""
    page.get_by_role("button", name=button).click()
    page.locator(".grading-progress").wait_for()
    if during:
        during()
    page.locator("[data-verdict]").wait_for(timeout=1_800_000)
    return page.locator("#grading").inner_text()


def test_submit_correct_resubmit_and_persist(browser, server, real_provider, worker, user, curriculum,  # noqa: F811
                                             monkeypatch):
    # A fixed problem of each kind keeps the screenshots comparable between runs.
    original = exercises.new_variation
    wanted = {"permissions": "build", "lvm": "new-volume"}
    monkeypatch.setattr(exercises, "new_variation", lambda family, level, previous=None: next(
        e for e in iter(lambda: original(family, level, previous), None) if e.scenario_key == wanted[family]))
    url = server[0].url
    page = sign_in(browser, url, "learner")
    page.on("pageerror", lambda e: print(f"  page error on {page.url}: {e.stack}", flush=True))

    step("permissions: ungraded")
    attempt, exercise = start_exercise(page, "permissions", 1, user)
    lab = attempt.lab
    term = Terminal(page)
    root_shell(term, lab.login_password)
    page.click("#rtab-grading")  # before a first submission the panel opens on "Learn" (1E)
    page.locator("#grading").scroll_into_view_if_needed()
    assert "Not graded yet" in page.locator("#grading").inner_text()
    shot(page, "01-ungraded")

    step("partly done: submit")
    run_all(term, exercise.reference[:2])
    text = graded(page, "Submit for grading", during=lambda: shot(page, "02-grading-in-progress"))
    assert "Not passed yet" in text and "Fail" in text
    shot(page, "03-partially-correct")
    assert exercise.reference[-1] not in page.content()

    step("ask why")
    page.get_by_role("button", name="Explain the failures").click()
    page.locator(".result-fail details").first.click()
    assert "Why" in page.locator(".result-fail").first.inner_text()
    shot(page, "04-failed-requirement")

    step("correct and resubmit on the same machine")
    connected(page)
    term.press("Enter")
    term.wait(r"# ")
    run_all(term, exercise.reference[2:])
    text = graded(page, "Submit for grading")
    assert "Passed" in text and "(100%)" in text
    shot(page, "05-permissions-passed")
    page.get_by_text("Submission history").click()
    page.get_by_text("Submission history").scroll_into_view_if_needed()
    shot(page, "09-submission-history")
    page.get_by_text("More", exact=True).click()  # moved into the "More" menu in 1E
    page.get_by_role("button", name="Finish exercise").click()
    page.wait_for_url("**/exercises/")
    attempt.refresh_from_db()
    assert attempt.status == Attempt.Status.PASSED
    while attempt.lab.__class__.objects.get(pk=lab.pk).status != "destroyed":
        time.sleep(2)

    step("LVM: configured by hand, not persistent")
    attempt, exercise = start_exercise(page, "lvm", 1, user)
    lab = attempt.lab
    term = Terminal(page)
    root_shell(term, lab.login_password)
    commands = [c.removeprefix("sudo ") for c in exercise.reference]
    device, mount = commands[3].split()[-1], commands[4].split()[-1]
    run_all(term, [*commands[:5], f"mount {device} {mount}"])
    text = graded(page, "Submit for grading", during=lambda: (
        page.locator("#grading-step", has_text="Rebooting").wait_for(timeout=900_000),
        shot(page, "07-reboot-verification")))
    assert "Temporary configuration" in text and "Not passed" in text
    shot(page, "08-persistence-failure")

    step("make it persistent and resubmit")
    connected(page)
    root_shell(Terminal(page), lab.login_password)
    term = Terminal(page)
    run_all(term, [f"echo '{device} {mount} xfs defaults 0 0' >> /etc/fstab", "systemctl daemon-reload",
                   "mount -a"])
    text = graded(page, "Submit for grading")
    assert "Passed" in text and "Survived the reboot" in text
    shot(page, "06-lvm-passed")

    step("journal, dashboard and a phone")
    assert Mistake.objects.filter(user=user).exists() and Evidence.objects.filter(user=user).exists()
    page.goto(reverse("grading:mistakes"))
    assert page.locator("[data-mistake]").count() > 0
    shot(page, "10-mistake-journal")
    page.goto(reverse("analytics:dashboard"))
    shot(page, "11-dashboard")
    phone = browser.new_context(viewport={"width": 390, "height": 844}, base_url=url,
                                device_scale_factor=2 if SHOTS else 1, storage_state=page.context.storage_state())
    small = phone.new_page()
    small.goto(reverse("exercises:workspace", args=[attempt.pk]) + "#grading")
    small.locator("[data-verdict]").wait_for()
    assert small.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    shot(small, "12-mobile")
    assert not page.problems, page.problems
