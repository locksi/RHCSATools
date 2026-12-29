"""Browser -> Django -> WebSocket -> lab service -> libvirt -> guest -> shell, with nothing faked.

Slow (several guest boots). Set RHCSA_SHOTS to a directory to keep screenshots.
Run on PostgreSQL (RHCSA_DB_NAME) as in production: a browser, a server and long operations
share the database.
"""
import os
import re
import time
from pathlib import Path

import pytest
from django.urls import reverse

from apps.exercises.models import Attempt
from apps.labs.models import LabEnvironment
from tests.conftest import PASSWORD
from tests.e2e.asgi import Server

sync_api = pytest.importorskip("playwright.sync_api")
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")
pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.virtualization, pytest.mark.e2e]

SHOTS = os.environ.get("RHCSA_SHOTS", "")
SLOW = 900_000  # milliseconds: an emulated boot


def step(message):
    print(f"  step: {message}", flush=True)


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=f"{SHOTS}/{name}.jpg", type="jpeg", quality=80)


class Terminal:
    """Types into xterm like a person and reads what is on the screen."""

    def __init__(self, page, port="serial"):
        self.page, self.port = page, port

    def screen(self):
        return self.page.locator(f"#screen-{self.port} .xterm-rows").inner_text().replace("\xa0", " ")

    def wait(self, pattern, seconds=90):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            found = re.search(pattern, self.screen())
            if found:
                return found
            self.page.wait_for_timeout(250)
        raise AssertionError(f"Timed out waiting for {pattern!r}. Screen:\n{self.screen()}")

    def focus(self):
        self.page.locator(f"#screen-{self.port} .xterm").click()

    def type(self, text, enter=True):
        self.focus()
        self.page.keyboard.type(text, delay=15)
        if enter:
            self.page.keyboard.press("Enter")

    def press(self, key):
        self.focus()
        self.page.keyboard.press(key)

    def run(self, command, pattern, seconds=90):
        self.type("clear")
        self.page.wait_for_timeout(400)
        self.type(command)
        return self.wait(pattern, seconds)

    def login(self, password, seconds=900):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.press("Enter")
            self.page.wait_for_timeout(3000)
            text = self.screen().rstrip()
            if re.search(r"\$$", text):
                return
            if text.endswith("login:"):
                self.type("student")
                self.wait("assword:", 60)
                self.type(password)
                try:
                    self.wait(r"\$\s*$|\$ \n|\]\$", 60)
                    return
                except AssertionError:
                    continue
            if text.endswith("assword:"):
                self.press("Enter")
        raise AssertionError(f"Could not log in:\n{self.screen()}")


@pytest.fixture
def server(settings):
    settings.ALLOWED_HOSTS = ["127.0.0.1"]
    instances = [Server().start()]
    yield instances
    instances[-1].stop()


@pytest.fixture
def browser():
    path = "/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists() else None
    with sync_api.sync_playwright() as playwright:
        instance = playwright.chromium.launch(executable_path=path)
        yield instance
        instance.close()


def sign_in(browser, url, username):
    context = browser.new_context(viewport={"width": 1440, "height": 900}, base_url=url,
                                  device_scale_factor=2 if SHOTS else 1)
    page = context.new_page()
    page.set_default_timeout(SLOW)
    page.problems = []
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    page.on("console", lambda m: "Content Security Policy" in m.text and page.problems.append(m.text))
    page.on("dialog", lambda d: d.accept())
    page.goto(reverse("accounts:login"))
    page.fill("#id_username", username)
    page.fill("#id_password", PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_url("**/")
    return page


def connected(page):
    page.locator("#ws-connection[data-state=connected]").wait_for()


def test_the_whole_path_with_a_real_guest(browser, server, real_provider, user, other_user, curriculum):
    url = server[0].url
    page = sign_in(browser, url, "learner")

    step("create a real lab from the web page (provision, boot, prepare the exercise)")
    page.goto(reverse("exercises:catalogue"))
    page.select_option("#level-permissions", "2")
    page.get_by_role("button", name="Start file permissions").click()
    page.wait_for_url(re.compile(r"/exercises/\d+/$"))
    workspace = page.url
    attempt = Attempt.objects.get(user=user)
    assert attempt.setup_state == "ready" and attempt.environment_type == "libvirt", attempt.setup_detail
    lab = attempt.lab
    connected(page)
    term = Terminal(page)

    step("log in through the browser")
    term.login(lab.login_password)
    assert term.run("whoami; tty; echo TERM=$TERM", r"TERM=xterm-256color").group(0)
    assert "student" in term.screen() and "/dev/ttyS0" in term.screen()
    shot(page, "connected-terminal")

    step("size follows the browser")
    size = term.run("stty size", r"(?m)^(\d+) (\d+)\s*$")
    page.set_viewport_size({"width": 1100, "height": 760})
    page.wait_for_timeout(5000)
    smaller = term.run("stty size", r"(?m)^(\d+) (\d+)\s*$")
    assert int(smaller.group(2)) < int(size.group(2)), (size.group(0), smaller.group(0))
    page.set_viewport_size({"width": 1440, "height": 900})

    step("output, colour, history, completion")
    term.run("ls --color=always /etc/ssh; echo SUM=$((6*7))", "SUM=42")
    assert page.locator("#screen-serial .xterm-rows span[class*=xterm-fg-]").count() > 0, "no ANSI colour"
    term.type("clear")
    term.type("ech", enter=False)
    term.press("Tab")
    term.type(" completed-$((1+1))")
    term.wait("completed-2")
    term.press("ArrowUp")
    term.press("Enter")
    term.wait(r"(?s)completed-2.*completed-2")

    step("Ctrl+C, Ctrl+Z and Ctrl+D")
    term.run("sleep 300; echo after", r"sleep 300")
    term.press("Control+c")
    term.run("echo interrupted=$?", r"interrupted=\d+")
    term.type("sleep 301")
    page.wait_for_timeout(1500)
    term.press("Control+z")
    term.wait("Stopped")
    term.run("kill %1; wait; echo jobs-$((0))done", "jobs-0done")
    term.type("cat > /tmp/eof.txt")
    term.type("end of input")
    term.press("Control+d")
    term.run("wc -l < /tmp/eof.txt; echo eof-$((0))ok", "eof-0ok")

    step("editors and pagers")
    term.type("vim /tmp/from-vim.txt")
    page.wait_for_timeout(4000)
    term.press("i")
    term.type("written in vim", enter=False)
    term.press("Escape")
    term.type(":wq")
    term.run("cat /tmp/from-vim.txt", r"(?m)^written in vim\s*$")
    term.type("nano /tmp/from-nano.txt")
    term.wait("GNU nano")
    term.type("written in nano", enter=False)
    term.press("Control+o")
    term.press("Enter")
    page.wait_for_timeout(1500)
    term.press("Control+x")
    term.run("cat /tmp/from-nano.txt", r"(?m)^written in nano\s*$")
    term.type("clear")
    term.type("less /etc/services")
    term.wait("services")
    term.type("q", enter=False)
    term.run("echo less-$((0))closed", "less-0closed")
    term.type("man chmod")
    term.wait("CHMOD|chmod\\(1\\)", 120)
    shot(page, "man-page")
    term.type("q", enter=False)
    term.run("echo man-$((0))closed", "man-0closed")
    term.type("top")
    term.wait("load average")
    shot(page, "top")
    term.type("q", enter=False)
    term.run("echo top-$((0))closed", "top-0closed")

    step("sudo and passwd prompts; secrets are not echoed")
    term.type("clear; sudo -k; sudo whoami")
    term.wait(r"\[sudo\] password for student")
    term.type(lab.login_password)
    term.wait(r"(?m)^root\s*$")
    assert lab.login_password not in term.screen()
    term.type("clear; passwd")
    term.wait("[Cc]urrent.*password|password:")
    term.press("Control+c")
    term.run("echo passwd-$((0))cancelled", "passwd-0cancelled")

    step("full screen")
    page.click("#term-full")
    page.wait_for_timeout(2000)
    term.run("stty size", r"(?m)^\d+ \d+\s*$")
    shot(page, "full-screen-terminal")
    page.evaluate("document.exitFullscreen()")
    page.wait_for_timeout(1000)

    step("a second terminal is its own console")
    page.click("#tab-tab1")
    connected(page)
    second = Terminal(page, "tab1")
    second.login(lab.login_password, 300)
    second.run("tty", "/dev/hvc0")
    second.run("echo from-second-$((0))tab", "from-second-0tab")
    page.click("#tab-serial")
    assert "from-second" not in term.screen()

    step("refresh keeps the session")
    term.run("MARK=$((1000+337)); echo mark=$MARK", "mark=1337")
    page.reload()
    connected(page)
    term.wait("mark=1337")
    term.run("echo still=$MARK", "still=1337")

    step("the server goes away and comes back: disconnected, reconnecting, recovered")
    port = server[0].port
    server[0].stop()
    page.locator("#term-overlay", has_text="Reconnecting").wait_for()
    shot(page, "reconnecting")
    server.append(Server(port).start())
    connected(page)
    term.run("echo back=$MARK", "back=1337")

    step("another learner cannot reach this lab")
    intruder = sign_in(browser, url, "someone")
    assert intruder.goto(workspace).status == 404
    refused = intruder.evaluate("""async (lab) => {
        const token = JSON.parse(document.body.getAttribute('hx-headers'))['X-CSRFToken'];
        const r = await fetch('/terminal/ticket/', {method: 'POST', headers: {'X-CSRFToken': token},
                              body: JSON.stringify({lab, machine: 'server', port: 'serial'})});
        return [r.status, await r.text()]; }""", str(lab.id))
    if refused[0] != 403:  # the 404 page has no token; repeat from a page that does
        intruder.goto(reverse("exercises:catalogue"))
        refused = intruder.evaluate("""async (lab) => {
            const token = JSON.parse(document.body.getAttribute('hx-headers'))['X-CSRFToken'];
            const r = await fetch('/terminal/ticket/', {method: 'POST', headers: {'X-CSRFToken': token},
                                  body: JSON.stringify({lab, machine: 'server', port: 'serial'})});
            return [r.status, await r.text()]; }""", str(lab.id))
    assert refused[0] == 403 and "ticket" not in refused[1], refused

    step("reboot the guest from inside and watch it boot")
    term.type("sudo systemctl reboot")
    page.wait_for_timeout(1500)
    if term.screen().rstrip().endswith(":"):
        term.type(lab.login_password)
    term.wait("Linux version|GRUB|Booting|Reached target|login:", 300)
    shot(page, "guest-rebooting")
    term.wait(r"login:", 900)
    term.login(lab.login_password)
    term.run("test -z \"$MARK\" && echo rebooted-$((0))clean", "rebooted-0clean")

    step("checkpoint, change, restore")
    page.get_by_role("button", name="Save and exit").click()
    page.wait_for_url("**/exercises/")
    page.goto(reverse("labs:home"))
    page.locator(f"form[action$='/{lab.id}/checkpoint/'] button").click()
    page.wait_for_load_state()
    page.goto(workspace)
    page.get_by_role("button", name="Power the machine on").click()
    connected(page)
    term.login(lab.login_password)
    term.run("sudo touch /srv/after-checkpoint; ls /srv; echo made-$((0))file", "made-0file|password")
    if "password for student" in term.screen():
        term.type(lab.login_password)
        term.wait("made-0file")
    page.get_by_role("button", name="Save and exit").click()
    page.wait_for_url("**/exercises/")
    page.goto(reverse("labs:home"))
    page.locator(f"form[action$='/{lab.id}/restore/'] button").click()
    page.wait_for_load_state()
    page.goto(workspace)
    page.get_by_role("button", name="Power the machine on").click()
    connected(page)
    term.login(lab.login_password)
    term.run("test -e /srv/after-checkpoint || echo restored-$((0))ok", "restored-0ok")

    step("reset the environment")
    term.run("touch ~/before-reset; echo before-$((0))reset", "before-0reset")
    page.get_by_role("button", name="Reset environment").click()
    page.wait_for_load_state()
    connected(page)
    attempt.refresh_from_db()
    assert attempt.reset_count == 1 and attempt.setup_state == "ready"
    term.login(lab.login_password)
    term.run("test -e ~/before-reset || echo reset-$((0))ok", "reset-0ok")

    step("destroy: every open terminal loses access")
    watcher = page.context.new_page()
    watcher.set_default_timeout(SLOW)
    watcher.goto(workspace)
    connected(watcher)  # takes the console over from the first window
    page.locator("#term-overlay", has_text="another window").wait_for()
    watcher.click("#tab-tab1")
    connected(watcher)
    page.click("#tab-tab1")
    page.get_by_role("button", name="End exercise").click()
    page.wait_for_url("**/exercises/")
    watcher.wait_for_function("document.querySelector('#ws-connection').dataset.state !== 'connected'", timeout=30_000)
    shot(watcher, "access-revoked")
    lab.refresh_from_db()
    assert lab.status == LabEnvironment.Status.DESTROYED and real_provider.call("list_labs") == []
    assert not page.problems, page.problems
