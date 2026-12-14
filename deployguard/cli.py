"""Local, single-writer command vocabulary. Never imported by the viewer."""

import argparse
import json
import os
import random
import signal
import sys
import time

from . import backup, db, monitor, release, runtime
from .core import MODE, PRIVATE, VERSIONS, GuardError, initialise, journal, load, locked, now, save
from .schema import Job


def emit(event, **fields):
    print(json.dumps({"at": now(), "event": event, **fields}, ensure_ascii=False), flush=True)


def launch(r):
    runtime.up(r)
    if not r.active:
        initial = release.deploy(r, "v1")
        if initial.status != "active":
            raise GuardError("Initial smoke failed")
    item = monitor.probe(r)
    if not item.ok:
        raise GuardError("The active route is not healthy")
    emit(
        "ready",
        version=r.active,
        engine=MODE,
        viewer="http://127.0.0.1:17420",
        orders="http://127.0.0.1:17421",
    )


def exercise(r):
    """Deliberate, scoped fault in our local synthetic app, always restarted."""
    launch(r)
    with db.owner() as conn:
        before = db.content(conn)
    if before[0] != 10_000:
        raise GuardError("Exercise requires the original 10,000 synthetic rows")
    if r.active != "v1":
        first = release.deploy(r, "v1")
        if first.status != "active":
            raise GuardError("Unable to select baseline")
    for _ in range(4):
        monitor.probe(r)
    second = release.deploy(r, "v2")
    emit("promoted", entry=second.model_dump())
    if second.status != "active" or not runtime.ready("edge", "v2"):
        raise GuardError("v2 promotion failed")
    if release.deploy(r, "v2").status != "unchanged":
        raise GuardError("Replay was not idempotent")
    monitor.probe(r)
    failure = release.deploy(r, "broken")
    emit("rejected", reason=failure.reason, active=r.active)
    if failure.reason != "unhealthy" or not runtime.ready("edge", "v2"):
        raise GuardError("Staging protection failed")
    monitor.probe(r)
    result = release.deploy(r, rollback=True)
    emit("rolled-back", entry=result.model_dump())
    if result.status != "active" or not runtime.ready("edge", "v1"):
        raise GuardError("Manual rollback failed")
    with db.owner() as conn:
        if before != db.content(conn):
            raise GuardError("DB contents changed during rollback")
    monitor.probe(r)
    baseline = len(r.incidents)
    stop_requested = time.monotonic()
    try:
        runtime.stop_web(r.active)
        stopped = time.monotonic()
        # Measure actual detection after confirmed stop, not Docker's graceful shutdown.
        while True:
            probe_started = time.monotonic()
            sample = monitor.probe(r)
            elapsed = time.monotonic() - stopped
            if sample.ok:
                raise GuardError("Service did not stop as requested")
            if len(r.incidents) > baseline:
                break
            if elapsed > 2 * r.interval_s + r.grace_s:
                raise GuardError("Alert did not arrive within target")
            time.sleep(max(0.03, r.interval_s - (time.monotonic() - probe_started)))
        if elapsed > 2 * r.interval_s + r.grace_s:
            raise GuardError("Alert latency exceeded target")
        monitor.probe(r)
        emit(
            "alert",
            elapsed_s=round(elapsed, 3),
            budget_s=r.interval_s * 2 + r.grace_s,
            stop_command_s=round(stopped - stop_requested, 3),
        )
    finally:
        runtime.start_web(r.active)
        if not runtime.wait_for(lambda: runtime.ready("edge", r.active), 20):
            raise GuardError("Service did not recover")
    for _ in range(3):
        monitor.probe(r)
    if [item.event for item in r.incidents[baseline:]] != ["opened", "recovered"]:
        raise GuardError("Unexpected alert sequence")
    emit("recovered", notifications=2)
    first_copy = backup.create(r)
    monitor.probe(r)
    latest = backup.create(r)
    emit("verified", rows=latest.rows, files=latest.files, bytes=latest.bytes, hash=latest.sha256)
    if first_copy.data_sha256 != latest.data_sha256:
        raise GuardError("Inconsistent dataset")
    drill = backup.drill(r)
    emit("restored", entry=drill.model_dump())
    if not drill.success:
        raise GuardError("Restore was not verified")
    backup.retain(r)
    for _ in range(5):
        monitor.probe(r)
    review = monitor.audit(r)
    emit("audited", findings={item.key: item.level for item in review.findings})
    if any(f.level == "critical" for f in review.findings):
        raise GuardError("Critical readiness finding")
    return 0


def perform(r, args):
    action = args.action
    if action == "up":
        launch(r)
    elif action == "exercise":
        return exercise(r)
    elif action in ("deploy", "rollback"):
        d = release.deploy(
            r, args.version if action == "deploy" else None, rollback=action == "rollback"
        )
        emit("deployment", entry=d.model_dump())
        if d.status in ("blocked", "reverted"):
            return 2
        monitor.probe(r)
    elif action == "probe":
        sample = monitor.probe(r)
        emit("probe", ok=sample.ok, latency_ms=sample.latency_ms)
        if not sample.ok:
            return 2
    elif action == "backup":
        entry = backup.create(r)
        emit("backup", entry=entry.model_dump())
        backup.retain(r)
    elif action == "verify":
        checks = [backup.verify(b) for b in r.backups if b.verify != "expired"]
        emit("verified", ok=sum(checks), checked=len(checks))
        if not checks or not all(checks):
            return 2
    elif action == "retention":
        emit("retention", expired=backup.retain(r))
    elif action == "drill":
        if args.plan:
            if args.max_age is None or args.backup_id is not None:
                raise GuardError("Use drill --plan --max-age SECONDS without --backup-id")
            decision = backup.recovery_plan(r, args.max_age)
            emit("recovery-plan", **decision)
            journal("recovery-plan", decision)
            if decision["proposed"] is None:
                return 2
        else:
            drill = backup.drill(r, backup_id=args.backup_id, max_age=args.max_age)
            emit("restore", entry=drill.model_dump())
    elif action == "audit":
        monitor.probe(r)
        for b in r.backups:
            if b.verify != "expired":
                backup.verify(b)
        report = monitor.audit(r)
        emit("audit", findings={f.key: f.level for f in report.findings})
        if any(f.level == "critical" for f in report.findings):
            return 2
    elif action == "reconcile":
        release.reconcile(r)
    elif action in ("stop-app", "start-app"):
        if not r.active:
            raise GuardError("No active app")
        (runtime.stop_web if action == "stop-app" else runtime.start_web)(r.active)
        emit(action, version=r.active)
    elif action == "down":
        runtime.down()
        emit("stopped", retained=True)
    return 0


def once(args):
    with locked():
        if args.action not in ("up", "exercise") and not (PRIVATE / "engine").is_file():
            raise GuardError("Start with ./dg up")
        initialise()
        if args.action == "reset-demo":
            emit("archived", folder=str(runtime.reset_demo()))
            return 0
        r = load()
        for old in r.jobs:
            if old.status == "running":
                old.status = "interrupted"
        action = args.action
        current = Job(at=now(), action=action, status="running")
        if action != "probe":
            r.jobs.append(current)
            save(r)
        try:
            result = perform(r, args)
            current.status = "blocked" if result else "done"
            return result
        except KeyboardInterrupt:
            current.status = "interrupted"
            raise
        except Exception:
            current.status = "failed"
            raise
        finally:
            if action != "probe":
                journal("job", current.model_dump())
                save(r)


def watch():
    # No unbounded job queue: at most one iteration and one exclusive lock.
    delay = 1
    while True:
        started = time.monotonic()
        try:
            with locked():
                if not (PRIVATE / "engine").exists():
                    raise GuardError("No workspace")
                r = load()
                if not r.active:
                    raise GuardError("No active release")
                item = monitor.probe(r)
                emit("probe", ok=item.ok, latency_ms=item.latency_ms)
                delay = 1
            time.sleep(max(0.05, r.interval_s - (time.monotonic() - started)))
        except GuardError:
            time.sleep(delay + random.uniform(0, 0.25))
            delay = min(delay * 2, 15)


def parser():
    p = argparse.ArgumentParser(description="DeployGuard · local synthetic lab only")
    sub = p.add_subparsers(dest="action", required=True)
    for command in (
        "up",
        "down",
        "probe",
        "watch",
        "reconcile",
        "rollback",
        "backup",
        "verify",
        "retention",
        "audit",
        "start-app",
    ):
        sub.add_parser(command)
    recovery = sub.add_parser("drill")
    recovery.add_argument("--plan", action="store_true", help="Inspect backup options; no restore")
    recovery.add_argument("--max-age", type=int, help="Permitted snapshot age in seconds")
    recovery.add_argument("--backup-id", help="Explicit snapshot ID from the local catalog")
    sub.add_parser("deploy").add_argument("version", choices=VERSIONS)
    for action in ("stop-app", "exercise", "reset-demo"):
        sub.add_parser(action).add_argument(
            "--confirm", choices=["ARCHIVE" if action == "reset-demo" else "TEST-LAB"], required=True
        )
    return p


def stop(signum, frame):
    raise KeyboardInterrupt


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop)
    args = parser().parse_args()
    try:
        if args.action == "watch":
            watch()
            return 0
        return once(args)
    except GuardError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        emit("interrupted")
        return 130
    except Exception as exc:
        # Never forward raw endpoint, driver or CLI errors. Details only by local debugging.
        print(f"{type(exc).__name__}: operation failed. See RUNBOOK.md.", file=sys.stderr)
        return 1
