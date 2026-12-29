"""One JSON request per connection over a Unix socket.

Access needs all of: permission to open the socket, an allowed peer user (when
configured) and the shared token. For a remote lab host the socket is forwarded
over SSH; labd never listens on a network port.
"""
import grp
import hmac
import json
import logging
import os
import socket
import socketserver
import struct
from pathlib import Path

from . import PROTOCOL
from .errors import LabdError
from .service import Service, dispatch

MAX_REQUEST = 64 * 1024
logger = logging.getLogger("labd")


class Handler(socketserver.StreamRequestHandler):
    timeout = 30

    console = None

    def handle(self):
        try:
            result = self._serve()
            if self.console is not None:
                return self._relay()
            response = {"ok": True, "result": result}
        except LabdError as exc:
            response = {"ok": False, "error": {"code": exc.code, "message": exc.message}}
        except Exception:
            logger.exception("Unexpected error")
            response = {"ok": False, "error": {"code": "failed", "message": "Internal labd error; see its log"}}
        try:
            self.wfile.write(json.dumps(response).encode() + b"\n")
        except OSError:
            pass  # the caller gave up; the operation itself is complete

    def _serve(self):
        server = self.server
        if server.allowed_uids:
            credentials = self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            if struct.unpack("3i", credentials)[1] not in server.allowed_uids:
                raise LabdError("auth", "This user may not use labd")
        line = self.rfile.readline(MAX_REQUEST + 1)
        if len(line) > MAX_REQUEST:
            raise LabdError("invalid", "Request too large")
        try:
            request = json.loads(line)
            token, verb = str(request["token"]), str(request["verb"])
            version, instance, args = request["v"], request["instance"], request.get("args", {})
        except (ValueError, KeyError, TypeError):
            raise LabdError("invalid", "Malformed request") from None
        if not hmac.compare_digest(token.encode(), server.token.encode()):
            raise LabdError("auth", "Wrong token")
        if version != PROTOCOL:
            raise LabdError("invalid", "Protocol version mismatch: update labd and the application together")
        result = dispatch(server.service, verb, instance, args)
        if verb == "console":
            self.console, result = result, None
        if verb not in {"readiness", "capacity", "list_images", "list_labs", "inspect_vm", "boot_ready",
                        "setup_status", "console_resize", "boot_state"}:
            logger.info("%s %s %s %s", instance, verb, args.get("lab", ""), args.get("vm", ""))  # never secrets
        return result

    def _relay(self):
        """After the reply line, the connection is the console: raw bytes both ways."""
        connection, session = self.connection, self.console
        connection.settimeout(10)
        connection.sendall(b'{"ok": true, "result": null}\n')
        session.attach(connection)
        try:
            while not session.closed:
                try:
                    data = connection.recv(4096)
                except TimeoutError:
                    continue
                if not data:
                    break
                session.write(connection, data)
        except OSError:
            pass
        finally:
            session.detach(connection)


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, service: Service, path: str, token: str, group: str = "", allowed_uids=()):
        self.service, self.token, self.allowed_uids = service, token, set(allowed_uids)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).unlink(missing_ok=True)
        previous = os.umask(0o117)
        try:
            super().__init__(path, Handler)
        finally:
            os.umask(previous)
        if group:
            os.chown(path, -1, grp.getgrnam(group).gr_gid)
