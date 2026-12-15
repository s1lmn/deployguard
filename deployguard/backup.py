"""Authenticated backup envelope and disposable PostgreSQL restore drill.

Only snapshots made by this lab with its own private key are accepted. There
is no archive upload or extraction of arbitrary tar members.
"""

import base64
import json
import os
import tempfile
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import db
from .app import order
from .core import (
    BACKUPS,
    FILES,
    PRIVATE,
    GuardError,
    age,
    epoch,
    journal,
    now,
    save,
    setting,
    sha,
    write,
)
from .schema import Backup, Drill, Report

ASSETS = ("catalog.json", "receipt.txt")
MAX_BYTES = 16 * 1024 * 1024


def key():
    return AESGCM(bytes.fromhex((PRIVATE / "archive").read_text().strip()))


def bundle_digest(files):
    return sha(json.dumps({name: sha(files[name]) for name in ASSETS}, sort_keys=True).encode())


def get_files(folder):
    files = {}
    for name in ASSETS:
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
            raise GuardError("Invalid lab file")
        files[name] = path.read_bytes()
    return files


def encode(raw):
    return base64.b64encode(raw).decode("ascii")


def envelope(meta: Backup):
    # Bind even the row count and snapshot timestamp to the authenticated ciphertext.
    return meta.model_dump_json(exclude={"verified_at", "verify", "sha256", "bytes"}).encode()


def location(meta: Backup):
    return BACKUPS / (meta.id + ".dgenc")


def unseal(meta: Backup):
    path = location(meta)
    if path.is_symlink() or path.stat().st_size != meta.bytes or meta.bytes > MAX_BYTES:
        raise GuardError("Unexpected archive size")
    sealed = path.read_bytes()
    if sha(sealed) != meta.sha256:
        raise GuardError("Archive checksum mismatch")
    plain = key().decrypt(sealed[:12], sealed[12:], envelope(meta))
    payload = json.loads(plain)
    if set(payload) != set(ASSETS) | {"dump"}:
        raise GuardError("Unexpected archive members")
    files = {name: base64.b64decode(payload[name], validate=True) for name in ASSETS}
    dump = base64.b64decode(payload["dump"], validate=True)
    if (
        not dump.startswith(b"PGDMP")
        or bundle_digest(files) != meta.files_sha256
        or len(files) != meta.files
    ):
        raise GuardError("Invalid archive payload")
    return dump, files


def verify(meta: Backup):
    if meta.verify == "expired":
        return False
    try:
        unseal(meta)
    except (InvalidTag, ValueError, OSError, GuardError):
        meta.verify = "invalid"
    else:
        meta.verify = "ok"
    meta.verified_at = now()
    return meta.verify == "ok"


def create(r: Report):
    at = now()
    files = get_files(FILES)
    count, digest, dump = db.dump()
    if files != get_files(FILES):
        raise GuardError("Asset changed during backup; retry")
    if count < 1:
        raise GuardError("Refusing empty backup")
    data = json.dumps(
        {"dump": encode(dump), **{name: encode(data) for name, data in files.items()}}
    ).encode()
    meta = Backup(
        id="b" + str(time.time_ns()),
        at=at,
        rows=count,
        files=len(files),
        data_sha256=digest,
        files_sha256=bundle_digest(files),
        bytes=0,
        sha256="0" * 64,
        verify="invalid",
        verified_at=at,
    )
    nonce = os.urandom(12)
    encrypted = nonce + key().encrypt(nonce, data, envelope(meta))
    if len(encrypted) > MAX_BYTES or location(meta).exists():
        raise GuardError("Lab archive quota or id conflict")
    meta.bytes = len(encrypted)
    meta.sha256 = sha(encrypted)
    write(location(meta), encrypted)
    r.backups.append(meta)
    ok = verify(meta)
    journal("backup", meta.model_dump())
    save(r)
    if not ok:
        raise GuardError("New backup failed verification; retention skipped")
    return meta


def retain(r: Report, keep=None):
    """A failed verify stops the *whole* prune cycle, including on newest corruption."""
    count = setting("DG_KEEP", 7, 1, 90) if keep is None else max(1, keep)
    # Duplicate catalog entries could otherwise point the prune loop at the very
    # file it just verified. A clock fault must never make that choice either.
    recent = available(r)
    if any(check_window(b, None) == "future" for b in recent):
        raise GuardError("Retention blocked: future snapshot; check the clock")
    if any(a.at < b.at for a, b in zip(recent, recent[1:], strict=False)):
        raise GuardError("Retention blocked: inconsistent snapshot chronology")
    states = [verify(b) for b in recent]
    save(r)
    if not recent or not all(states):
        raise GuardError("Retention blocked: verify failed or no good backup")
    for old in recent[count:]:
        if not verify(recent[0]):
            raise GuardError("Last verified backup unavailable; retention stopped")
        location(old).unlink()
        old.verify = "expired"
        journal("expired", {"id": old.id})
        save(r)
    return max(0, len(recent) - count)


def available(r: Report) -> list[Backup]:
    current = [b for b in r.backups if b.verify != "expired"]
    if len({b.id for b in r.backups}) != len(r.backups):
        raise GuardError("Ambiguous backup id; inspect the catalog")
    return sorted(current, key=lambda b: b.id, reverse=True)


def check_window(meta: Backup, max_age: int | None):
    """Clock skew must not turn a future snapshot into a zero-second RPO."""
    delta = time.time() - epoch(meta.at)
    if delta < 0:
        return "future"
    if max_age is not None and delta > max_age:
        return "too_old"
    return "eligible"


def recovery_plan(r: Report, max_age: int):
    """Inspect local envelopes, never restore, prune, or write a database."""
    if max_age < 1:
        raise GuardError("Specify a positive --max-age in seconds")
    snapshots = available(r)
    checked = [(b, verify(b)) for b in snapshots]
    candidates = []
    proposed = None
    for b, valid in checked:
        state = check_window(b, max_age) if valid else "invalid"
        if proposed is None and state == "eligible":
            proposed = b.id
        candidates.append({"id": b.id, "at": b.at, "state": state})
    return {
        "max_age_s": max_age,
        "proposed": proposed,
        "fallback": bool(proposed and proposed != snapshots[0].id),
        "candidates": candidates,
    }


def drill(r: Report, *, backup_id: str | None = None, max_age: int | None = None):
    # No silent fallback when a newer copy fails: an older one may lose orders.
    if (backup_id and max_age is None) or (max_age is not None and max_age < 1):
        raise GuardError("Explicit restore requires positive --max-age in seconds")
    choices = available(r)
    if backup_id is not None:
        choices = [b for b in choices if b.id == backup_id]
    if not choices:
        raise GuardError("No matching non-expired backup")
    selected = choices[0]
    start = time.monotonic()
    result = Drill(
        at=now(),
        backup=selected.id,
        rows=0,
        files=0,
        checksums=False,
        read_test=False,
        isolated=False,
        rpo_s=age(selected.at),
        rto_s=0,
        success=False,
    )
    try:
        if not verify(selected):
            raise GuardError("Drill stopped: backup failed verification")
        archive, files = unseal(selected)
        if check_window(selected, max_age) != "eligible":
            raise GuardError("Snapshot date outside recovery window; inspect drill --plan")
        with (
            tempfile.TemporaryDirectory(dir=PRIVATE) as tmp,
            db.restore_database(selected.id, archive) as name,
        ):
            folder = Path(tmp)
            for filename, data in files.items():
                write(folder / filename, data)
            restored = get_files(folder)
            with db.owner(name) as conn:
                result.isolated = (
                    conn.execute("SELECT current_database()").fetchone()[0] == name != db.DATABASE
                )
                result.rows, digest = db.content(conn)
            result.files = len(restored)
            result.checksums = (
                digest == selected.data_sha256
                and result.rows == selected.rows
                and bundle_digest(restored) == selected.files_sha256
                and result.files == selected.files
            )
            with db.read_db(name) as reader:
                result.read_test = (
                    order(reader, 1) == {"id": 1, "sku": 2, "cents": 113}
                    and order(reader, 10_000) is not None
                    and order(reader, 2_147_483_647) is None
                    and json.loads(restored["catalog.json"])["schema"] == 1
                )
            if not (result.isolated and result.checksums and result.read_test):
                raise GuardError("Restored data did not pass acceptance")
        result.success = True
    finally:
        result.rto_s = round(time.monotonic() - start, 3)
        r.drills.append(result)
        journal("drill", result.model_dump())
        save(r)
    return result
