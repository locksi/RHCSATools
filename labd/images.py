"""Registry of read-only base images and installation media.

Images are copied into the state directory, checksummed and made read-only. Labs
never write to them: every disk is a qcow2 overlay.
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import validate
from .errors import LabdError

COMPATIBILITY = {("rhel", "10"): "target", ("almalinux", "10"): "compatible-development"}
GIB = 1024 ** 3


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def run(argv: list[str], stdin: str | None = None) -> str:
    """Run a fixed program with validated arguments. Never a shell."""
    try:
        done = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=600, check=False)
    except FileNotFoundError:
        raise LabdError("unavailable", f"{argv[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise LabdError("failed", f"{argv[0]} timed out") from None
    if done.returncode:
        raise LabdError("failed", f"{argv[0]} failed: {done.stderr.strip()[-200:]}")
    return done.stdout


def qcow2_info(path: Path) -> dict:
    info = json.loads(run(["qemu-img", "info", "--output=json", "-f", "qcow2", "--", str(path)]))
    specific = info.get("format-specific", {}).get("data", {})
    if info.get("backing-filename") or specific.get("data-file"):
        # Otherwise a crafted image could expose any host file or disk to a lab.
        raise LabdError("invalid", "The image refers to another file; flatten it first (qemu-img convert)")
    return info


def _manifest(path: Path | None) -> list[str]:
    """One "name version" line per installed package."""
    return [line.strip() for line in path.read_text().splitlines() if line.strip()] if path else []


class Registry:
    def __init__(self, state_dir: Path, kind: str = "images"):
        self.kind = kind
        self.directory = state_dir / kind
        self.suffix = ".qcow2" if kind == "images" else ".iso"

    def prepare(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        self.directory.chmod(0o711)

    def path(self, ident: str) -> Path:
        return self.directory / (validate.image_id(ident) + self.suffix)

    def _meta(self, ident: str) -> Path:
        return self.directory / (validate.image_id(ident) + ".json")

    def get(self, ident: str) -> dict:
        try:
            return json.loads(self._meta(ident).read_text())
        except FileNotFoundError:
            raise LabdError("not_found", f"No {self.kind[:-1]} called {ident} is registered") from None

    def list(self) -> list[dict]:
        if not self.directory.is_dir():
            return []
        return [json.loads(p.read_text()) for p in sorted(self.directory.glob("*.json"))]

    def _write(self, record: dict):
        target = self._meta(record["id"])
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(record, indent=2))
        temporary.chmod(0o644)
        os.replace(temporary, target)

    def register(self, source: Path, ident: str, distro: str, version: str, *, arch: str = "x86_64",
                 expected_sha256: str = "", packages: Path | None = None, notes: str = "") -> dict:
        self.prepare()
        distro = validate.name(distro, "distribution")
        validate.image_id(version)
        validate.image_id(arch.replace("_", "-"))
        if self._meta(ident).exists():
            raise LabdError("conflict", f"{ident} is already registered")
        if not source.is_file():
            raise LabdError("not_found", f"No such file: {source}")
        checksum = sha256_of(source)
        if expected_sha256 and checksum != expected_sha256.lower():
            raise LabdError("invalid", "The file does not match the expected SHA-256 checksum")
        virtual_gib = 0
        if self.kind == "images":
            info = qcow2_info(source)
            virtual_gib = -(-info["virtual-size"] // GIB)
        target = self.path(ident)
        shutil.copyfile(source, target)
        target.chmod(0o444)
        stat = target.stat()
        record = {
            "id": ident, "distro": distro, "version": version, "arch": arch,
            "format": "qcow2" if self.kind == "images" else "iso", "sha256": checksum,
            "virtual_size_gib": virtual_gib, "size_bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns,
            "registered_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "compatibility": COMPATIBILITY.get((distro, version.split(".")[0]), "mechanics-only"),
            "validation": "registered", "boot_verified_at": "",
            "packages": _manifest(packages), "notes": notes[:500],
        }
        self._write(record)
        return record

    def verify(self, ident: str, *, full: bool = False) -> dict:
        """Refuse an image that changed. The full checksum runs when size or time differ, or on request."""
        record = self.get(ident)
        path = self.path(ident)
        try:
            stat = path.stat()
        except FileNotFoundError:
            raise LabdError("not_found", f"The file for {ident} is missing") from None
        if full or stat.st_size != record["size_bytes"] or stat.st_mtime_ns != record["mtime_ns"]:
            if sha256_of(path) != record["sha256"]:
                record["validation"] = "checksum-mismatch"
                self._write(record)
                raise LabdError("invalid", f"{ident} no longer matches its recorded checksum")
            record.update(size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns)
            if record["validation"] == "checksum-mismatch":
                record["validation"] = "registered"
            self._write(record)
        return record

    def mark_boot_verified(self, ident: str):
        record = self.get(ident)
        if not record["boot_verified_at"]:
            record["boot_verified_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
            record["validation"] = "boot-verified"
            self._write(record)

    def remove(self, ident: str):
        self.get(ident)
        self.path(ident).unlink(missing_ok=True)
        self._meta(ident).unlink()
