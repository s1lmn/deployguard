"""Stage → smoke → graceful edge reload → post-check; no destructive DB rollback."""

import json
import re
import subprocess
import threading
import time

from . import db, runtime
from .core import PRIVATE, ROOT, VERSIONS, GuardError, journal, now, run, save, sha, write
from .schema import Deployment, Reason, Release, Report

PENDING = PRIVATE / "pending-switch.json"


def manifest(version):
    if version not in VERSIONS:
        raise GuardError("Version is not allowlisted")
    files = (
        "deployguard/app.py",
        "deployguard/__init__.py",
        "requirements-app.txt",
        "ops/schema.sql",
        "Dockerfile.app",
    )
    body = "".join(f"{path}:{sha((ROOT / path).read_bytes())}\n" for path in files)
    git_commit = None
    try:
        revision = run(["git", "rev-parse", "HEAD"]).stdout.decode().strip()
        clean = not run(["git", "status", "--porcelain", "--", *files]).stdout
        if clean and re.fullmatch("[a-f0-9]{40}", revision):
            git_commit = revision
    except (OSError, subprocess.SubprocessError):
        pass
    return Release(
        at=now(),
        version=version,
        image=f"deployguard/orders:{version}-1.0.0",
        image_id=runtime.image_digest(version),
        artifact=sha((version + "\n" + body).encode()),
        commit=git_commit,
    )


def previous(r: Report):
    return next(
        (d.version for d in reversed(r.deployments) if d.status == "active" and d.version != r.active),
        None,
    )


def measure_switch(version):
    readings = []
    stop = threading.Event()

    def probe():
        while not stop.is_set():
            stamp = time.monotonic()
            value = runtime.health("edge")
            readings.append((stamp, value))
            stop.wait(0.03)

    thread = threading.Thread(target=probe, daemon=True)
    thread.start()
    started = time.monotonic()
    try:
        runtime.route(version)

        # A graceful Nginx reload briefly overlaps old and new workers.
        # Require stable routing across that window, not one lucky request.
        def stable():
            if not runtime.ready("edge", version):
                return False
            time.sleep(0.16)
            return runtime.ready("edge", version) and runtime.health("edge") == version

        ok = runtime.wait_for(stable, 5)
    finally:
        stop.set()
        thread.join(timeout=2)
    elapsed = time.monotonic() - started
    readings.append((time.monotonic(), runtime.health("edge")))
    periods = [(b[0] - a[0]) * 1000 for a, b in zip(readings, readings[1:], strict=False)]
    observed = sum(delta for i, delta in enumerate(periods) if not readings[i][1])
    return ok, {
        "switch_ms": round(elapsed * 1000, 2),
        "probes": len(readings),
        "failed_probes": sum(1 for _, ok in readings if not ok),
        "outage_ms": round(observed, 2),
        "resolution_ms": round(max(periods, default=0), 2),
    }


def deploy(r: Report, version=None, *, rollback=False):
    if PENDING.exists():
        raise GuardError("Interrupted switch: run reconcile")
    if rollback:
        version = previous(r)
    if version not in VERSIONS:
        raise GuardError("No compatible previous release or unknown slot")
    old = r.active
    runtime.start_web(version)
    try:
        if not runtime.wait_for(lambda: runtime.request(version)[0] != 0, 12):
            raise GuardError("Staging process unavailable")
        release = manifest(version)
        r.releases.append(release)
        journal("manifest", release.model_dump())
        params = {
            "at": now(),
            "version": version,
            "previous": old,
            "action": "rollback" if rollback else "deploy",
            "artifact": release.artifact,
        }
        schema = db.current_schema()
        if not release.min_schema <= schema <= release.max_schema:
            entry = Deployment(**params, status="blocked", smoke="skipped", reason="incompatible")
        elif old and runtime.health("edge") != old:
            raise GuardError("Current route is unhealthy or differs from ledger")
        elif not runtime.ready(version, version):
            entry = Deployment(**params, status="blocked", smoke="failed", reason="unhealthy")
        elif old == version:
            entry = Deployment(**params, status="unchanged", smoke="ok", reason="unchanged")
        else:
            write(PENDING, json.dumps({"old": old, "new": version}))
            save(r)
            ok, metrics = measure_switch(version)
            if not ok:
                runtime.route(old)
                if old and not runtime.wait_for(lambda: runtime.ready("edge", old)):
                    raise GuardError("Previous route requires manual reconciliation")
                entry = Deployment(
                    **params, status="reverted", smoke="failed", reason="postcheck", **metrics
                )
            else:
                r.active = version
                reason: Reason = "manual" if rollback else "promotion" if old else "initial"
                entry = Deployment(**params, status="active", smoke="ok", reason=reason, **metrics)
        r.deployments.append(entry)
        journal("deployment", entry.model_dump())
        save(r)
        PENDING.unlink(missing_ok=True)
        return entry
    finally:
        if version == "broken":
            runtime.stop_web(version)


def reconcile(r):
    if not PENDING.exists():
        return
    # The last committed report is authoritative. Never guess a new route.
    if r.active and not runtime.ready(r.active, r.active):
        raise GuardError("Committed slot unavailable; restore it first")
    runtime.route(r.active)
    if not runtime.wait_for(
        lambda: runtime.ready("edge", r.active) if r.active else runtime.request("edge")[0] == 503
    ):
        raise GuardError("Edge requires manual inspection")
    journal("reconciled", {"active": r.active})
    PENDING.unlink()
