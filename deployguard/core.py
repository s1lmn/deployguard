"""Local runner primitives. Nothing from this module is shipped with the dashboard."""

import fcntl
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .schema import Report

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".deployguard"
PRIVATE = HOME / "private"
EXPORT = HOME / "public"
REPORT = EXPORT / "report.json"
BACKUPS = PRIVATE / "backups"
FILES = HOME / "assets"
NGINX = HOME / "edge"
BASE = 17420
PORTS = {
    "dashboard": BASE,
    "edge": BASE + 1,
    "v1": BASE + 2,
    "v2": BASE + 3,
    "broken": BASE + 4,
    "db": BASE + 5,
}
VERSIONS = ("v1", "v2", "broken")
MODE = os.getenv("DG_ENGINE", "native")


class GuardError(RuntimeError):
    """Only operator-safe constant messages may cross the CLI boundary."""


def setting(key, default, low, high):
    try:
        value = int(os.getenv(key, str(default)))
    except ValueError:
        raise GuardError(f"Invalid integer: {key}") from None
    if value < low or value > high:
        raise GuardError(f"{key}: allowed range {low}..{high}")
    return value


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def epoch(at):
    return datetime.fromisoformat(at).timestamp()


def age(at):
    return round(max(0, time.time() - epoch(at)), 3)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(path: Path, data: bytes | str, perms: int = 0o600):
    if path.is_symlink():
        raise GuardError("Symlink is not a lab artifact")
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(data.encode() if isinstance(data, str) else data)
            tmp.flush()
            os.fchmod(tmp.fileno(), perms)
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
        fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def prepare():
    if MODE not in ("compose", "native"):
        raise GuardError("DG_ENGINE must be native or compose")
    if os.geteuid() == 0:
        raise GuardError("Run as an unprivileged deploy user")
    for path in (HOME, PRIVATE, EXPORT, BACKUPS, FILES, NGINX):
        if path.is_symlink():
            raise GuardError("Invalid workspace")
        path.mkdir(exist_ok=True, mode=0o700)
        if path.stat().st_uid != os.getuid():
            raise GuardError("Unexpected workspace owner")
        path.chmod(0o755 if path in (EXPORT, FILES, NGINX) else 0o700)


def initialise():
    # Losing the public catalog does not mean the encrypted archive is empty.
    # Do not silently generate replacement secrets or overwrite the catalog.
    if not REPORT.exists() and any(BACKUPS.glob("*.dgenc")):
        raise GuardError("Local catalog missing; recover matching report and keys first")
    marker = PRIVATE / "engine"
    if marker.exists() and marker.read_text() != MODE:
        raise GuardError("Use the original DG_ENGINE or a fresh demo checkout")
    if not marker.exists():
        write(marker, MODE)
    for name in ("db", "reader", "archive"):
        secret = PRIVATE / name
        if secret.is_symlink():
            raise GuardError("Unexpected secret path")
        if not secret.exists():
            if REPORT.exists():
                raise GuardError("Missing local key: restore the private workspace first")
            write(secret, secrets.token_hex(32))
        if secret.stat().st_mode & 0o077:
            raise GuardError("Local secret permissions must be 0600")
    write(PRIVATE / "pgpass", f"127.0.0.1:{PORTS['db']}:*:dg_owner:{(PRIVATE / 'db').read_text()}\n")
    for name, text in {
        "receipt.txt": "Demo order 1: 113 cents\n",
        "catalog.json": '{"dataset":"orders","schema":1}\n',
    }.items():
        if not (FILES / name).exists():
            write(FILES / name, text, 0o644)


def load() -> Report:
    if REPORT.exists():
        r = Report.model_validate_json(REPORT.read_bytes())
        if r.mode != MODE:
            raise GuardError("Wrong engine for existing snapshot")
    else:
        r = Report(
            generated_at=now(),
            mode="native" if MODE == "native" else "compose",
            interval_s=5,
            grace_s=2,
            cooldown_s=180,
        )
    r.interval_s = setting("DG_INTERVAL", 5, 1, 300)
    r.grace_s = setting("DG_GRACE", 2, 0, 600)
    r.cooldown_s = setting("DG_COOLDOWN", 180, 10, 86400)
    return r


def save(r: Report):
    r.generated_at = now()
    for field, maximum in [
        ("jobs", 80),
        ("samples", 720),
        ("audits", 20),
        ("incidents", 200),
        ("releases", 200),
        ("deployments", 200),
        ("drills", 100),
    ]:
        setattr(r, field, getattr(r, field)[-maximum:])
    r.backups = [b for b in r.backups if b.verify != "expired"] + [
        b for b in r.backups if b.verify == "expired"
    ][-10:]
    r.backups.sort(key=lambda b: b.id)
    data = r.model_dump_json(indent=2)
    Report.model_validate_json(data)
    write(REPORT, data + "\n", 0o644)


@contextmanager
def locked():
    prepare()
    with (PRIVATE / "runner.lock").open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise GuardError("Another local operation is running") from None
        yield


def run(args, *, timeout=40, env=None, stdin=None, check=True):
    """No shell and no raw command output in the report or public logs."""
    return subprocess.run(
        [str(arg) for arg in args],
        check=check,
        input=stdin,
        capture_output=True,
        cwd=ROOT,
        timeout=timeout,
        env=env,
    )


def compose(*args, timeout=90, check=True, stdin=None):
    return run(
        ["docker", "compose", "-p", "dg-isolated-lab", "-f", "ops/compose.lab.yaml", *args],
        timeout=timeout,
        check=check,
        stdin=stdin,
        env={**os.environ, "DG_UID": str(os.getuid()), "DG_GID": str(os.getgid())},
    )


def journal(kind, payload):
    with (PRIVATE / "events.jsonl").open("a", encoding="utf-8") as out:
        print(
            json.dumps({"kind": kind, "at": now(), "record": payload}, separators=(",", ":")), file=out
        )
        out.flush()
        os.fsync(out.fileno())
