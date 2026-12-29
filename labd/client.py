"""Client for the labd socket. Used by the web application and the command line."""
import json
import socket

from . import PROTOCOL
from .errors import LabdError

TIMEOUTS = {"create_vm": 300, "create_checkpoint": 280, "restore_checkpoint": 280, "validate_image": 600}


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
