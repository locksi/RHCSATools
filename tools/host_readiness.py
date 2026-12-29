#!/usr/bin/env python3
"""Report whether this machine can host RHCSA Mastery Lab virtual machines.

Read-only: it writes nothing unless you pass --output. Exit status is 0 when
ready (warnings allowed) and 1 when a required check fails.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

from apps.labs.readiness import DEFAULT_STORAGE, render_text, run_checks  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.add_argument("--output", type=Path, help="also write the JSON report to this file")
    parser.add_argument("--storage-path", default=DEFAULT_STORAGE, help="where VM images will live")
    args = parser.parse_args(argv)
    report = run_checks(storage_path=args.storage_path)
    print(json.dumps(report, indent=2) if args.json else render_text(report))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    return 1 if report["verdict"] == "not_ready" else 0


if __name__ == "__main__":
    sys.exit(main())
