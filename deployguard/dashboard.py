"""Viewer process. Deliberately has no import of runner, DB, Docker or backup code."""

import os
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import ValidationError

from .schema import Alert, Audit, Backup, Deployment, Drill, Release, Report

UI = Path(__file__).parent / "ui"
SOURCE = Path(os.environ.get("DG_REPORT", Path(__file__).resolve().parents[1] / "evidence/report.json"))
app = FastAPI(title="DeployGuard · evidence API", version="1.0.0", docs_url=None, redoc_url=None)
visits: deque[float] = deque()


@app.middleware("http")
async def headers(request: Request, call_next):
    now = time.monotonic()
    while visits and visits[0] < now - 1:
        visits.popleft()
    if request.method != "GET":
        result = Response(status_code=405, headers={"Allow": "GET"})
    elif len(visits) >= 75:
        result = Response(status_code=429, headers={"Retry-After": "1"})
    elif (
        request.query_params
        or request.headers.get("content-length", "0") != "0"
        or "transfer-encoding" in request.headers
    ):
        result = Response(status_code=400)
    else:
        visits.append(now)
        result = await call_next(request)
    result.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "X-Frame-Options": "DENY",
        }
    )
    return result


def snapshot() -> Report:
    try:
        if SOURCE.is_symlink() or SOURCE.stat().st_size > 2_097_152:
            raise ValueError()
        return Report.model_validate_json(SOURCE.read_bytes())
    except (OSError, ValueError, ValidationError):
        raise HTTPException(status_code=503, detail="snapshot-unavailable") from None


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(UI / "index.html")


@app.get("/ui.css", include_in_schema=False)
def style():
    return FileResponse(UI / "ui.css", media_type="text/css")


@app.get("/ui.js", include_in_schema=False)
def script():
    return FileResponse(UI / "ui.js", media_type="application/javascript")


@app.get("/logo.svg", include_in_schema=False)
def icon():
    return FileResponse(UI / "logo.svg", media_type="image/svg+xml")


Snapshot = Annotated[Report, Depends(snapshot)]


@app.get("/releases")
def releases(r: Snapshot) -> list[Release]:
    return r.releases


@app.get("/deployments")
def deployments(r: Snapshot) -> list[Deployment]:
    return r.deployments


@app.get("/health-summary")
def health_summary(r: Snapshot):
    return {
        "at": r.generated_at,
        "active": r.active,
        "samples": r.samples,
        "uptime_pct": round(sum(s.ok for s in r.samples) / len(r.samples) * 100, 2)
        if r.samples
        else None,
        "interval_s": r.interval_s,
        "grace_s": r.grace_s,
        "cooldown_s": r.cooldown_s,
    }


@app.get("/incidents")
def incidents(r: Snapshot) -> list[Alert]:
    return r.incidents


@app.get("/backups")
def backups(r: Snapshot) -> list[Backup]:
    return r.backups


@app.get("/restore-drills")
def restore_drills(r: Snapshot) -> list[Drill]:
    return r.drills


@app.get("/audit-report")
def audit_report(r: Snapshot) -> list[Audit]:
    return r.audits


@app.get("/report.json", response_model=Report)
def report(r: Snapshot):
    return JSONResponse(
        r.model_dump(mode="json"),
        headers={"Content-Disposition": 'attachment; filename="deployguard-report.json"'},
    )


class MetricsText(PlainTextResponse):
    media_type = "text/plain; version=0.0.4; charset=utf-8"


@app.get("/metrics", response_class=MetricsText)
def metrics(r: Snapshot):
    if not r.samples:
        return "# No observations yet\n"
    s = r.samples[-1]
    values = {
        "up": int(s.ok),
        "latency_ms": s.latency_ms,
        "cpu_pct": s.cpu_pct,
        "ram_pct": s.ram_pct,
        "disk_pct": s.disk_pct,
        "observations": len(r.samples),
        "sample_time_seconds": datetime.fromisoformat(s.at).timestamp(),
    }
    if r.drills:
        values.update(rto_seconds=r.drills[-1].rto_s, rpo_seconds=r.drills[-1].rpo_s)
    return "".join(f"# TYPE dg_{key} gauge\ndg_{key} {value}\n" for key, value in values.items())
