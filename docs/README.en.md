# DeployGuard · Release and recovery checks for an online store

What happens if the next release is broken or the latest backup is corrupt? I built a small store lab where the operator can answer those questions before putting an online shop at risk.

[Russian overview](../README.md) · [Watch the 69-second demo](https://raw.githubusercontent.com/s1lmn/deployguard/main/evidence/demo.mp4) · [Screenshots](../evidence/screenshots/) · [Latest CI runs](https://github.com/s1lmn/deployguard/actions/workflows/ci.yml)

## Try a decision without installing anything

Download the repository and open [public-demo/index.html](../public-demo/index.html) locally. Click **EN**, then change the age limit from **5 min** to **15 min**. Choosing the 14:18 snapshot at 14:30 puts twelve minutes of changes at risk. Download the plan and inspect `restore_executed: false`. Try clock drift, change the window or reset. There are nine fixed scenarios, no credentials, uploads or remote operations. The bottom section shows historical evidence, not the result of your choices.

![A 15-minute window makes an earlier backup eligible](../evidence/screenshots/06-planner.png)

## What ran in the lab

| Business risk | Check | Observed result |
|---|---|---|
| A release breaks checkout | Stage the candidate, check HTTP and order reads, then reload Nginx | Healthy v2 passed. An unhealthy candidate never took traffic. |
| A rollback loses orders | Check schema compatibility and compare order digests | A compatible rollback preserved the data. A staged schema mismatch blocked rollback. |
| An archive cannot be restored | Verify the encrypted copy and restore into a separate PostgreSQL database | 10,000 synthetic orders and two files matched. A damaged latest backup failed closed; fallback required an explicit choice. |
| A bad clock or ambiguous ID causes deletion | Validate archive chronology before retention | Duplicate IDs, future timestamps and inconsistent chronology blocked pruning in tests. |

[Native run, 15 Dec 2026](../evidence/native-2026-12-15.jsonl): v2 took 383.52 ms to switch, with no failed probes out of nine. An intentional service stop triggered one alert in 1.077 s and a recovery notification. The isolated restore took 0.187 s. These are local observations on a tiny dataset. Discrete probes do not prove zero downtime, and the exercise does not establish a 24-hour recovery point objective.

## Run locally

```sh
git clone https://github.com/s1lmn/deployguard.git
cd deployguard
docker compose up --build
```

Open [the viewer](http://127.0.0.1:17420), select EN and inspect releases, incidents, backups and the audit. The viewer reads a sanitized report and cannot deploy anything. Stop with `docker compose down`.

To reproduce the **live** exercise, use a separate clean checkout as an unprivileged user on an isolated Linux host with Python 3.12, Node.js, Nginx, PostgreSQL and its client utilities on PATH. See the [runbook](../RUNBOOK.md#native) first. Stop the viewer to free port 17420.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-dev.txt
.venv/bin/python -m playwright install chromium
scripts/check.sh --exercise
```

The exercise starts local services, deliberately stops and restarts its own synthetic service, tests recovery, then stops the lab. It refuses to overwrite an existing workspace. The [browser checks](../tests/demo_browser.py) and [policy tests](../tests/test_public_demo.py) also validate the isolated showcase.

## Scope

Python, FastAPI, PostgreSQL, Nginx, Prometheus, Grafana and GitHub Actions. This is a single-host engineering project, not a managed hosting service. The offline exercise is a model, not an administrative dashboard. Local Ansible sandbox execution could not create a Unix socket in the latest run. Docker tests run separately in CI; privileged provisioning, remote deployment and firewall changes have not been tested on a customer machine. [Architecture](../ARCHITECTURE.md) · [Security](../SECURITY.md) · [Limitations](../LIMITATIONS.md) · [Full report](../TEST_REPORT.md).
