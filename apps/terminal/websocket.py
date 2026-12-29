"""The terminal WebSocket, as a plain ASGI application.

Protocol: the first message is {"type": "auth", "ticket": ..., "rows": ..., "cols": ...}.
After that the browser sends {"type": "input", "data": text} and {"type": "resize", ...};
the server sends console bytes as binary frames and {"type": "status", ...} as text.
Nothing typed or displayed is logged.
"""
import asyncio
import json
import logging
import time
from contextlib import suppress
from urllib.parse import urlsplit

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import get_user
from django.db import close_old_connections
from django.http import HttpRequest
from django.http.cookie import parse_cookie
from django.http.request import split_domain_port, validate_host
from django.utils.module_loading import import_string

from apps.labs.providers import get_provider
from apps.labs.providers.base import ProviderError, VMRef

from . import services

logger = logging.getLogger(__name__)
PATH = "/ws/terminal/"
CLOSE_UNAUTHORIZED, CLOSE_REVOKED, CLOSE_LIMIT, CLOSE_TAKEN_OVER, CLOSE_CONSOLE = 4001, 4003, 4008, 4009, 4010


def database(function):
    def wrapped(*args):
        close_old_connections()
        try:
            return function(*args)
        finally:
            close_old_connections()
    return sync_to_async(wrapped, thread_sensitive=True)


def origin_allowed(headers) -> bool:
    """Browsers always send Origin on WebSockets. It must be this site."""
    origin, host = headers.get("origin", ""), headers.get("host", "")
    if not origin or not host:
        return False
    if origin in settings.CSRF_TRUSTED_ORIGINS:
        return True
    parts = urlsplit(origin)
    allowed = settings.ALLOWED_HOSTS or (["localhost", "127.0.0.1", "[::1]"] if settings.DEBUG else [])
    domain, _ = split_domain_port(host)
    return parts.scheme in {"http", "https"} and parts.netloc.lower() == host.lower() and bool(domain) \
        and validate_host(domain, allowed)


def authenticate(cookie_header):
    """The same session and password-hash checks as an HTTP request."""
    key = parse_cookie(cookie_header).get(settings.SESSION_COOKIE_NAME, "")
    request = HttpRequest()
    request.session = import_string(settings.SESSION_ENGINE + ".SessionStore")(key or None)
    user = get_user(request)
    return (user, request.session.session_key) if user.is_authenticated else (None, "")


class Bucket:
    """Token bucket: `burst` at once, refilled at `rate` per second."""

    def __init__(self, rate, burst):
        self.rate, self.burst, self.level, self.at = rate, burst, burst, time.monotonic()

    def take(self, amount) -> bool:
        now = time.monotonic()
        self.level = min(self.burst, self.level + (now - self.at) * self.rate)
        self.at = now
        if amount > self.level:
            return False
        self.level -= amount
        return True


def _size(message, key, low, high, default):
    value = message.get(key)
    return value if type(value) is int and low <= value <= high else default


class Terminal:
    def __init__(self, scope, receive, send):
        self.scope, self.receive, self.send = scope, receive, send
        self.headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}

    async def close(self, code, reason):
        with suppress(Exception):
            await self.send({"type": "websocket.send", "text": json.dumps(
                {"type": "status", "state": "closed", "code": code, "message": reason})})
            await self.send({"type": "websocket.close", "code": code})

    async def __call__(self):
        if (await self.receive())["type"] != "websocket.connect":
            return
        if self.scope.get("path") != PATH or not origin_allowed(self.headers):
            await self.send({"type": "websocket.close", "code": CLOSE_UNAUTHORIZED})  # refused: HTTP 403
            return
        user, session_key = await database(authenticate)(self.headers.get("cookie", ""))
        if user is None:
            await self.send({"type": "websocket.close", "code": CLOSE_UNAUTHORIZED})
            return
        await self.send({"type": "websocket.accept"})
        hello = await self._hello()
        if hello is None:
            await self.close(CLOSE_UNAUTHORIZED, "No ticket was presented.")
            return
        try:
            record, machine = await database(services.open_session)(user, session_key, hello.get("ticket"))
        except services.TerminalDenied as exc:
            await self.close(CLOSE_UNAUTHORIZED, str(exc))
            return
        try:
            code, reason = await self._serve(record, machine, hello, session_key)
        except Exception:
            logger.exception("Terminal %s failed", record.pk)
            code, reason = CLOSE_CONSOLE, "The terminal failed on the server."
        await database(services.close_session)(record.pk, reason)
        if code:
            await self.close(code, reason)

    async def _hello(self):
        try:
            event = await asyncio.wait_for(self.receive(), services.limits()["auth_seconds"])
            text = event.get("text") or ""
            message = json.loads(text) if len(text) <= 1000 else None
        except (TimeoutError, ValueError):
            return None
        return message if isinstance(message, dict) and message.get("type") == "auth" else None

    async def _serve(self, record, machine, hello, session_key):
        ref = VMRef(lab_id=str(record.lab_id), name=machine)
        provider = await database(lambda: get_provider(record.lab.provider, record.lab.host))()
        try:
            console = await asyncio.to_thread(provider.open_console, ref, record.port)
        except ProviderError as exc:
            return CLOSE_CONSOLE, str(exc)
        reader, writer = await asyncio.open_connection(sock=console)
        await self.send({"type": "websocket.send", "text": json.dumps({"type": "status", "state": "connected"})})
        resize = asyncio.Queue(maxsize=1)

        def want_size(message):
            size = (_size(message, "rows", 5, 300, 24), _size(message, "cols", 20, 500, 80))
            if resize.full():
                resize.get_nowait()  # only the newest size matters
            resize.put_nowait(size)

        async def output():
            while data := await reader.read(16384):
                await self.send({"type": "websocket.send", "bytes": data})
            return CLOSE_CONSOLE, "The console closed (the machine stopped, or another window took over)."

        async def keyboard():
            limit = services.limits()
            volume = Bucket(limit["input_bytes_per_second"], limit["input_burst_bytes"])
            frequency = Bucket(limit["messages_per_second"], limit["messages_per_second"] * 2)
            touched = 0.0
            while True:
                event = await self.receive()
                if event["type"] == "websocket.disconnect":
                    return 0, "disconnected"
                text = event.get("text")
                if text is None or len(text) > limit["message_bytes"]:
                    return CLOSE_LIMIT, "A message was too large or not text."
                if not frequency.take(1):
                    return CLOSE_LIMIT, "Input arrived too fast."
                try:
                    message = json.loads(text)
                    kind = message["type"]
                except (ValueError, TypeError, KeyError):
                    return CLOSE_LIMIT, "Malformed message."
                if kind == "resize":
                    want_size(message)
                elif kind == "input" and isinstance(message.get("data"), str):
                    data = message["data"].encode("utf-8", "replace")
                    while not volume.take(len(data)):  # a long paste waits; it is not dropped
                        if len(data) > volume.burst:
                            return CLOSE_LIMIT, "A message was too large."
                        await asyncio.sleep(0.05)
                    writer.write(data)
                    await writer.drain()
                    if time.monotonic() - touched > 20:
                        touched = time.monotonic()
                        await database(services.mark_activity)(record.lab_id)
                else:
                    return CLOSE_LIMIT, "Unknown message."

        async def sizes():
            while True:
                size = await resize.get()
                # Not deduplicated: the guest forgets the size when it reboots.
                with suppress(ProviderError):  # the guest agent may not be up yet
                    await asyncio.to_thread(provider.console_resize, ref, record.port, *size)
                await asyncio.sleep(0.5)

        async def watch():
            while True:
                await asyncio.sleep(services.limits()["recheck_seconds"])
                reason = await database(services.check_session)(record.pk, session_key)
                if reason:
                    return (CLOSE_TAKEN_OVER if reason == "taken over" else CLOSE_REVOKED), (
                        "This console was opened in another window." if reason == "taken over" else reason)

        want_size(hello)
        tasks = [asyncio.create_task(job()) for job in (output, keyboard, watch, sizes)]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            code, reason = next(iter(done)).result()
            if code == CLOSE_CONSOLE:  # say why, if the database already knows
                why = await database(services.check_session)(record.pk, session_key)
                if why:
                    code = CLOSE_TAKEN_OVER if why == "taken over" else CLOSE_REVOKED
                    reason = "This console was opened in another window." if why == "taken over" else why
            return code, reason
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()


async def application(scope, receive, send):
    await Terminal(scope, receive, send)()
