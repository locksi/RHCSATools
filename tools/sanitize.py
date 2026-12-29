#!/usr/bin/env python3
"""Remove secrets and identifying details from report files before they are shared.

Usage: python3 tools/sanitize.py DIRECTORY [--secret-file FILE ...]
Secrets from RHCSA_DB_PASSWORD and RHCSA_SECRET_KEY are removed too.
"""
import argparse
import getpass
import os
import pathlib
import re
import socket
import sys

LAB_SUBNET = "10.66.0."
PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[private key]"),
    (re.compile(r"\$6\$[./A-Za-z0-9]+\$[./A-Za-z0-9]+"), "[password hash]"),
    (re.compile(r"(?i)\b(password|passwd|token|secret)([\"']?\s*[:=]\s*)(?!\[)(\"[^\"]*\"|'[^']*'|\S+)"),
     r"\1\2[removed]"),
    (re.compile(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", re.I), "[mac]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b"), "[email]"),
)
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
IPV6 = re.compile(r"\b(?:[0-9a-f]{1,4}:){4,7}[0-9a-f]{1,4}\b|\bfe80::[0-9a-f:]+", re.I)


def _keep_address(address):
    return address.startswith((LAB_SUBNET, "127.", "0.")) or address == "1.1.1.1"


def clean(text: str, secrets=(), names=()) -> str:
    for secret in secrets:
        if len(secret) >= 8:  # very short values would blank ordinary text
            text = text.replace(secret, "[removed]")
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    text = IPV4.sub(lambda m: m.group() if _keep_address(m.group()) else "[ip]", text)
    text = IPV6.sub("[ipv6]", text)
    for name, label in names:
        if len(name) >= 3 and name not in {"root", "localhost", "fedora"}:
            text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", label, text)
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=pathlib.Path)
    parser.add_argument("--secret-file", action="append", default=[], type=pathlib.Path)
    args = parser.parse_args(argv)
    secrets = [os.environ.get(n, "") for n in ("RHCSA_DB_PASSWORD", "RHCSA_SECRET_KEY")]
    secrets += [f.read_text().strip() for f in args.secret_file if f.is_file()]
    host = socket.gethostname()
    names = [(host, "[host]"), (host.split(".")[0], "[host]"),
             (os.environ.get("SUDO_USER") or getpass.getuser(), "[user]")]
    for path in args.directory.iterdir():
        if path.is_file():
            path.write_text(clean(path.read_text(errors="replace"), secrets, names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
