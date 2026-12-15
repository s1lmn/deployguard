"""Read-only checks; alerts go to a local sink. Neither checks nor audit deploy."""

import json
import ssl
import time
from pathlib import Path
from typing import Literal

import psutil

from . import backup, db, runtime
from .core import FILES, HOME, NGINX, PRIVATE, GuardError, age, epoch, journal, now, save, setting, write
from .schema import Alert, Audit, Finding, Report, Sample


def tls_days():
    # Fixed offline certificate file; no network targets configurable by a viewer.
    cert = HOME / "lab-chain.pem"
    if not cert.exists():
        return None
    from cryptography import x509

    try:
        if cert.is_symlink() or cert.stat().st_size > 64 * 1024:
            return -1
        end = x509.load_pem_x509_certificate(cert.read_bytes()).not_valid_after_utc.timestamp()
        return int((end - time.time()) // 86400)
    except (OSError, ValueError, ssl.SSLError):
        return -1


def transition(state, ok, stamp, grace, cooldown):
    instant = epoch(stamp)
    initial = state.get("since", instant)
    elapsed = round(max(0, instant - initial), 3)
    count = state.get("failed", 0)
    event: Literal["opened", "reminder", "recovered"] | None = None
    if ok:
        if state.get("open"):
            event = "recovered"
        state = {}
    else:
        count += 1
        state.update(since=initial, failed=count)
        if not state.get("open") and count >= 2 and elapsed >= grace:
            state.update(open=True, notified=instant)
            event = "opened"
        elif state.get("open") and instant - state["notified"] >= cooldown:
            state.update(notified=instant)
            event = "reminder"
    alert = Alert(at=stamp, event=event, duration_s=elapsed, failed_checks=count) if event else None
    return state, alert


def probe(r: Report):
    start = time.monotonic()
    version = runtime.health("edge")
    latency = round((time.monotonic() - start) * 1000, 2)
    disk = psutil.disk_usage(str(HOME))
    item = Sample(
        at=now(),
        ok=bool(version and version == r.active),
        version=version,
        latency_ms=latency,
        cpu_pct=psutil.cpu_percent(interval=0.06),
        ram_pct=psutil.virtual_memory().percent,
        disk_pct=disk.percent,
        free_mb=disk.free // 1048576,
        tls_days=tls_days(),
        services=runtime.service_status(),
    )
    r.samples.append(item)
    state_path = PRIVATE / "incident.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    state, event = transition(state, item.ok, item.at, r.grace_s, r.cooldown_s)
    if event:
        r.incidents.append(event)
        journal("notification", event.model_dump())
        with (PRIVATE / "notifications.jsonl").open("a") as sink:
            print(event.model_dump_json(), file=sink)
    write(state_path, json.dumps(state))
    save(r)
    return item


def disk_check(free_mb, pct):
    floor = setting("DG_MIN_FREE_MB", 512, 1, 10**9)
    return Finding(
        key="disk",
        level="critical" if free_mb < 64 else "warning" if free_mb < floor or pct >= 90 else "ok",
        value=free_mb,
        limit=floor,
    )


def allowed_file(path: Path):
    return path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077


def backup_finding(r: Report) -> Finding:
    """Never turn a negative age into a healthy zero-age backup."""
    limit = 86400
    try:
        current = backup.available(r)
    except GuardError:
        current = []
    if not current or any(backup.check_window(b, None) == "future" for b in current):
        return Finding(key="backup", level="critical", value=None, limit=limit)
    newest = current[0]
    stale = age(newest.at)
    inconsistent = any(a.at < b.at for a, b in zip(current, current[1:], strict=False))
    return Finding(
        key="backup",
        level="critical"
        if inconsistent or newest.verify != "ok"
        else "warning"
        if stale > limit or any(b.verify != "ok" for b in current)
        else "ok",
        value=stale,
        limit=limit,
    )


def audit(r: Report):
    if not r.samples:
        raise ValueError("A health sample is required")
    sample = r.samples[-1]
    last = r.drills[-1] if r.drills else None
    files_ok = all(allowed_file(PRIVATE / name) for name in ("reader", "db", "archive", "pgpass"))
    tls = sample.tls_days
    active = r.active
    services: dict[str, bool] = {str(k): v for k, v in sample.services.items()}
    running = all(services.get(s, False) for s in ["db", "edge", "dashboard", active] if s)
    schema_ok = db.running() and db.current_schema() == 1
    config = NGINX / "nginx.conf"
    correct = (
        config.is_file()
        and config.read_text() == runtime.edge_config(active)
        and (FILES / "catalog.json").is_file()
    )
    checks = [
        Finding(key="health", level="ok" if sample.ok else "critical", value=sample.ok),
        Finding(
            key="cpu", level="warning" if sample.cpu_pct >= 95 else "ok", value=sample.cpu_pct, limit=95
        ),
        disk_check(sample.free_mb, sample.disk_pct),
        Finding(
            key="memory",
            level="warning" if sample.ram_pct >= 90 else "ok",
            value=sample.ram_pct,
            limit=90,
        ),
        Finding(
            key="tls",
            level="not_applicable"
            if tls is None
            else "critical"
            if tls < 1
            else "warning"
            if tls < 15
            else "ok",
            value=tls,
            limit=15,
        ),
        Finding(key="permissions", level="ok" if files_ok else "critical", value=files_ok),
        backup_finding(r),
        Finding(
            key="restore",
            level="warning"
            if not last
            else "critical"
            if not last.success
            else "warning"
            if last.rto_s > 900 or last.rpo_s > 86400
            else "ok",
            value=last.rto_s if last else None,
            limit=900,
        ),
        Finding(key="schema", level="ok" if schema_ok else "critical", value=schema_ok),
        Finding(
            key="routing",
            level="ok" if active and sample.version == active else "critical",
            value=bool(active and sample.version == active),
        ),
        Finding(key="config", level="ok" if correct else "critical", value=correct),
        Finding(key="services", level="ok" if running else "critical", value=running),
    ]
    result = Audit(at=now(), findings=checks)
    r.audits.append(result)
    journal("audit", result.model_dump())
    save(r)
    return result
