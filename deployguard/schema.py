"""Closed, typed export boundary. No free-text log, URL, command or credential fields."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Version = Literal["v1", "v2", "broken"]
Moment = Annotated[str, Field(pattern=r"^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
BackupId = Annotated[str, Field(pattern=r"^b[0-9]{19}$")]
Percent = Annotated[float, Field(ge=0, le=100)]
Number = Annotated[float, Field(ge=0)]
Count = Annotated[int, Field(ge=0)]
Reason = Literal[
    "initial", "promotion", "manual", "unhealthy", "incompatible", "postcheck", "unchanged", "reconciled"
]
Check = Literal[
    "health",
    "disk",
    "memory",
    "tls",
    "permissions",
    "backup",
    "restore",
    "schema",
    "routing",
    "config",
    "cpu",
    "services",
]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_assignment=True, strict=True)


class Release(Record):
    version: Version
    artifact: Digest
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")] | None
    image: Annotated[str, Field(pattern=r"^deployguard/orders:(v1|v2|broken)-1\.0\.0$")]
    image_id: Digest | None = None
    env_ref: Literal["reader-file-v1"] = "reader-file-v1"
    min_schema: int = 1
    max_schema: int = 1
    at: Moment


class Deployment(Record):
    at: Moment
    version: Version
    previous: Version | None
    action: Literal["deploy", "rollback"]
    status: Literal["active", "blocked", "unchanged", "reverted"]
    smoke: Literal["ok", "failed", "skipped"]
    reason: Reason
    artifact: Digest
    switch_ms: Number | None = None
    probes: Count = 0
    failed_probes: Count = 0
    outage_ms: Number | None = None
    resolution_ms: Number | None = None


class Sample(Record):
    at: Moment
    ok: bool
    version: Version | None
    latency_ms: Number
    cpu_pct: Percent
    ram_pct: Percent
    disk_pct: Percent
    free_mb: Count
    tls_days: int | None
    services: dict[Literal["edge", "db", "v1", "v2", "dashboard", "broken"], bool]


class Alert(Record):
    at: Moment
    event: Literal["opened", "reminder", "recovered"]
    key: Literal["edge-unavailable"] = "edge-unavailable"
    duration_s: Number
    failed_checks: Count


class Backup(Record):
    at: Moment
    id: BackupId
    bytes: Count
    rows: Count
    files: Count
    sha256: Digest
    data_sha256: Digest
    files_sha256: Digest
    verify: Literal["ok", "invalid", "expired"]
    verified_at: Moment


class Drill(Record):
    at: Moment
    backup: BackupId
    rows: Count
    files: Count
    checksums: bool
    read_test: bool
    isolated: bool
    rpo_s: Number
    rto_s: Number
    success: bool


class Finding(Record):
    key: Check
    level: Literal["ok", "warning", "critical", "not_applicable"]
    value: float | bool | None
    limit: Number | None = None


class Audit(Record):
    at: Moment
    findings: list[Finding]


class Job(Record):
    at: Moment
    action: Literal[
        "up",
        "deploy",
        "rollback",
        "backup",
        "verify",
        "retention",
        "drill",
        "audit",
        "down",
        "exercise",
        "probe",
        "reconcile",
        "stop-app",
        "start-app",
    ]
    status: Literal["running", "done", "failed", "interrupted", "blocked"]


class Report(Record):
    generated_at: Moment
    mode: Literal["native", "compose"]
    active: Version | None = None
    interval_s: Number
    grace_s: Number
    cooldown_s: Number
    releases: list[Release] = Field(default_factory=list)
    deployments: list[Deployment] = Field(default_factory=list)
    samples: list[Sample] = Field(default_factory=list)
    incidents: list[Alert] = Field(default_factory=list)
    backups: list[Backup] = Field(default_factory=list)
    drills: list[Drill] = Field(default_factory=list)
    audits: list[Audit] = Field(default_factory=list)
    jobs: list[Job] = Field(default_factory=list)
