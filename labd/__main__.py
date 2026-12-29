"""python3 -m labd serve | check | image ... | media ... | purge"""
import argparse
import json
import logging
import signal
import sys
import threading
from pathlib import Path

from .config import load, read_token
from .errors import LabdError
from .host import LibvirtHost
from .server import Server
from .service import Service

DEFAULT_CONFIG = "/etc/rhcsa/labd.toml"


def build(config):
    service = Service(config, LibvirtHost(config.libvirt_uri, config.allow_emulation))
    service.prepare()
    return service


def main(argv=None):
    parser = argparse.ArgumentParser(prog="labd")
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="run the service")
    commands.add_parser("check", help="report whether this host can run labs")
    for kind in ("image", "media"):
        actions = commands.add_parser(kind).add_subparsers(dest="action", required=True)
        register = actions.add_parser("register")
        register.add_argument("file", type=Path)
        register.add_argument("--id", required=True)
        register.add_argument("--distro", required=True, help="rhel, almalinux, ...")
        register.add_argument("--version", required=True)
        register.add_argument("--sha256", default="", help="checksum published by the vendor")
        register.add_argument("--packages", type=Path, help="optional package list, one per line")
        register.add_argument("--notes", default="")
        actions.add_parser("list")
        for name in ("verify", "remove"):
            actions.add_parser(name).add_argument("id")
    purge = commands.add_parser("purge", help="destroy every lab labd created (not images)")
    purge.add_argument("--instance", default="default")
    purge.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)

    try:
        config = load(args.config)
        service = build(config)
        if args.command == "serve":
            logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
            if not service.host.kvm() and not config.allow_emulation:
                logging.warning("/dev/kvm is missing: labs will not be offered")
            server = Server(service, config.socket_path, read_token(config.token_file),
                            config.socket_group, config.allowed_uids)
            signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
            with server:
                logging.info("labd listening on %s", config.socket_path)
                server.serve_forever()
        elif args.command == "check":
            report = service.readiness("default")
            print(json.dumps(report, indent=2))
            return 0 if report["ready"] else 1
        elif args.command in {"image", "media"}:
            registry = service.images if args.command == "image" else service.media
            if args.action == "register":
                result = registry.register(args.file, args.id, args.distro, args.version,
                                           expected_sha256=args.sha256, packages=args.packages, notes=args.notes)
            elif args.action == "list":
                result = registry.list()
            elif args.action == "verify":
                result = registry.verify(args.id, full=True)
            else:
                if args.command == "image" and any(
                        args.id == m["image_id"] for p in service.labs.glob("*/lab.json")
                        for m in json.loads(p.read_text())["vms"].values()):
                    raise LabdError("conflict", "A lab still uses that image")
                result = registry.remove(args.id)
            if result is not None:
                print(json.dumps(result, indent=2))
        elif args.command == "purge":
            labs = service.list_labs(args.instance)
            if not args.yes:
                print(f"{len(labs)} lab(s) would be destroyed: {', '.join(labs) or 'none'}. Add --yes.")
                return 0
            for lab in labs:
                service.destroy_lab(args.instance, lab)
            print(f"Destroyed {len(labs)} lab(s).")
    except LabdError as exc:
        print(f"labd: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
