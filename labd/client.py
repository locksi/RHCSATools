"""Client for the labd socket. Used by the web application and the command line."""
import json
import socket

from . import PROTOCOL
from .errors import LabdError

TIMEOUTS = {"create_vm": 300, "create_checkpoint": 280, "restore_checkpoint": 280, "validate_image": 600,
            "collect_facts": 130}


def call(socket_path: str, token: str, instance: str, verb: str, timeout: float | None = None, **args):
    request = {"v": PROTOCOL, "token": token, "instance": instance, "verb": verb, "args": args}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(timeout or TIMEOUTS.get(verb, 60))
            connection.connect(socket_path)
            connection.sendall(json.dumps(request).encode() + b"\n")
            with connection.makefile("rb") as stream:
                line = stream.readline()
    except TimeoutError:
        raise LabdError("unavailable", f"labd did not answer in time ({verb})") from None
    except OSError as exc:
        raise LabdError("unavailable", f"Cannot reach labd: {exc.strerror or exc}") from None
    try:
        response = json.loads(line)
    except ValueError:
        raise LabdError("unavailable", "labd closed the connection without an answer") from None
    if not response.get("ok"):
        error = response.get("error", {})
        raise LabdError(error.get("code", "failed"), error.get("message", "labd error"))
    return response.get("result")


def open_console(socket_path: str, token: str, instance: str, **args) -> socket.socket:
    """Like call("console"), but the connection stays open and becomes the console byte stream."""
    request = {"v": PROTOCOL, "token": token, "instance": instance, "verb": "console", "args": args}
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.settimeout(20)
        connection.connect(socket_path)
        connection.sendall(json.dumps(request).encode() + b"\n")
        line = b""
        while not line.endswith(b"\n") and len(line) < 4096:  # byte by byte: console output follows at once
            byte = connection.recv(1)
            if not byte:
                break
            line += byte
        response = json.loads(line)
        if not response.get("ok"):
            error = response.get("error", {})
            raise LabdError(error.get("code", "failed"), error.get("message", "labd error"))
    except (OSError, ValueError):
        connection.close()
        raise LabdError("unavailable", "Cannot open the console") from None
    except LabdError:
        connection.close()
        raise
    connection.settimeout(None)
    return connection
