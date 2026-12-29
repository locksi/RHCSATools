"""WebSocket to Django to labd over its socket, ending at a fake console that only echoes.

This proves the plumbing and the authorization. It is not evidence of a working terminal:
that is tests/virtualization/.
"""
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from asgiref.sync import sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.contrib.auth import logout
from django.test import Client

from apps.labs import services as labs
from apps.terminal import services
from apps.terminal.models import TerminalSession
from apps.terminal.websocket import application

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.simulated]
ORIGIN = "http://localhost"


@pytest.fixture
def world(user, real_lab_settings, settings):
    settings.ALLOWED_HOSTS = ["localhost"]
    settings.RHCSA_TERMINAL = {**settings.RHCSA_TERMINAL, "recheck_seconds": 0.1}
    lab = labs.create_lab(user, "single", start=True)
    client = Client()
    client.force_login(user)
    return real_lab_settings, lab, client


class Browser:
    def __init__(self, client, origin=ORIGIN, path="/ws/terminal/", cookie=True):
        headers = [(b"host", b"localhost"), (b"origin", origin.encode())]
        if cookie:
            headers.append((b"cookie", f"sessionid={client.session.session_key}".encode()))
        self.received = b""  # everything the console has sent to this browser
        self.app = ApplicationCommunicator(application, {"type": "websocket", "path": path, "headers": headers})

    async def connect(self):
        await self.app.send_input({"type": "websocket.connect"})
        return await self.app.receive_output(5)

    async def send(self, message):
        text = message if isinstance(message, str) else json.dumps(message)
        await self.app.send_input({"type": "websocket.receive", "text": text})

    async def until(self, wanted, seconds=5):
        """Read messages until `wanted(message)`; returns everything read."""
        seen, deadline = [], time.monotonic() + seconds
        while time.monotonic() < deadline:
            seen.append(await self.app.receive_output(seconds))
            if wanted(seen):
                return seen
        raise AssertionError(seen)

    async def output(self, needle: bytes):
        while needle not in self.received:
            message = await self.app.receive_output(5)
            self.received += message.get("bytes") or b""

    async def closed(self):
        seen = await self.until(lambda s: s[-1]["type"] == "websocket.close")
        status = [json.loads(m["text"]) for m in seen if m.get("text")]
        return seen[-1]["code"], status[-1]["message"] if status else ""


def ticket(user, client, lab, port="serial"):
    return services.issue_ticket(user, client.session.session_key, lab.pk, "server", port)


async def opened(user, client, lab, port="serial"):
    browser = Browser(client)
    assert (await browser.connect())["type"] == "websocket.accept"
    token = await sync_to_async(ticket)(user, client, lab, port)
    await browser.send({"type": "auth", "ticket": token, "rows": 30, "cols": 100})
    await browser.output(b"fake console")
    return browser


def run(coroutine):
    # In its own thread: the browser tests leave Playwright's event loop running in the main one.
    with ThreadPoolExecutor(1) as pool:
        pool.submit(asyncio.run, coroutine).result()


@pytest.mark.parametrize("options", [
    {"origin": "http://evil.example"}, {"cookie": False}, {"path": "/ws/other/"}])
def test_bad_handshakes_are_refused(world, options):
    _, _, client = world

    async def scenario():
        reply = await Browser(client, **options).connect()
        assert reply == {"type": "websocket.close", "code": 4001}

    run(scenario())


def test_a_bad_ticket_gets_no_console(world):
    labd, _, client = world

    async def scenario():
        browser = Browser(client)
        await browser.connect()
        await browser.send({"type": "auth", "ticket": "x" * 43})
        code, message = await browser.closed()
        assert code == 4001 and "ticket" in message

    run(scenario())
    assert not labd.host.consoles


def test_bytes_and_size_travel_both_ways_and_reconnect_replays(world, user):
    labd, lab, client = world

    async def scenario():
        browser = await opened(user, client, lab)
        await browser.send({"type": "input", "data": "echo héllo\r"})
        await browser.output("echo héllo\r".encode())
        await browser.send({"type": "resize", "rows": 40, "cols": 132})
        await asyncio.sleep(1.2)
        await browser.app.send_input({"type": "websocket.disconnect", "code": 1001})
        await browser.app.wait(5)
        again = await opened(user, client, lab)
        await again.output("echo héllo".encode())  # the recent screen comes back
        await again.app.send_input({"type": "websocket.disconnect", "code": 1001})
        await again.app.wait(5)

    run(scenario())
    lines = [line for _, line in labd.host.channel_lines]
    assert "resize ttyS0 30 100" in lines and "resize ttyS0 40 132" in lines
    assert len(labd.host.consoles) == 1  # one stream to the machine, reused
    assert not TerminalSession.objects.filter(closed_at__isnull=True).exists()


def test_extra_tabs_use_their_own_consoles(world, user):
    labd, lab, client = world

    async def scenario():
        one = await opened(user, client, lab)
        two = await opened(user, client, lab, "tab1")
        await two.send({"type": "input", "data": "only-in-tab-two"})
        await two.output(b"only-in-tab-two")
        assert await one.app.receive_nothing(0.3)

    run(scenario())
    assert [device for _, device, _ in labd.host.consoles] == [None, "ua-tab1"]


def test_a_second_window_takes_over_and_the_first_is_told(world, user):
    _, lab, client = world

    async def scenario():
        first = await opened(user, client, lab)
        second = await opened(user, client, lab)
        code, message = await first.closed()
        assert code == 4009 and "another window" in message
        await second.send({"type": "input", "data": "still here"})
        await second.output(b"still here")

    run(scenario())


def sign_out(client):
    from django.http import HttpRequest

    request = HttpRequest()
    request.session = client.session
    from django.contrib.auth import get_user
    request.user = get_user(request)
    logout(request)


@pytest.mark.parametrize("event,expected", [
    ("logout", "signed out"), ("destroy", "destroyed"), ("reset", "replaced"), ("stop", "powered off")])
def test_live_connections_close_when_access_ends(world, user, event, expected):
    _, lab, client = world

    async def scenario():
        browser = await opened(user, client, lab)
        if event == "logout":
            await sync_to_async(sign_out)(client)
        else:
            await sync_to_async(labs.perform)(user, lab.id, event)
        code, message = await browser.closed()
        assert code in (4003, 4010) and expected in message

    run(scenario())


@pytest.mark.parametrize("message", ["x" * 40000, "not json", {"type": "exec", "command": "id"},
                                     {"type": "input", "data": 5}])
def test_oversized_or_unknown_messages_end_the_connection(world, user, message):
    labd, lab, client = world

    async def scenario():
        browser = await opened(user, client, lab)
        await browser.send(message)
        assert (await browser.closed())[0] == 4008

    run(scenario())
    assert all(stream.written == b"" for _, _, stream in labd.host.consoles)


def test_input_floods_are_cut_off(world, user, settings):
    settings.RHCSA_TERMINAL = {**settings.RHCSA_TERMINAL, "messages_per_second": 5}
    _, lab, client = world

    async def scenario():
        browser = await opened(user, client, lab)
        for _ in range(40):
            await browser.send({"type": "input", "data": "a"})
        assert (await browser.closed())[0] == 4008

    run(scenario())


def test_nothing_typed_is_logged(world, user, caplog):
    _, lab, client = world

    async def scenario():
        browser = await opened(user, client, lab)
        await browser.send({"type": "input", "data": "hunter2-secret-password"})
        await browser.output(b"hunter2")

    with caplog.at_level("DEBUG"):
        run(scenario())
    assert "hunter2" not in caplog.text and lab.login_password not in caplog.text
