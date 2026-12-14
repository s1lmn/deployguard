"""Optional local Prometheus + Grafana, loopback only; no initial admin created.

Requires installed binaries on PATH and DG_GRAFANA_HOME pointing at an unpacked
official distribution or its /usr/share/grafana directory. Stop with Ctrl+C.
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".deployguard/private/metrics"
OPS = ROOT / "ops"


def stop(signum, frame):
    raise KeyboardInterrupt


def serve():
    if "DG_GRAFANA_HOME" not in os.environ:
        raise SystemExit("Set DG_GRAFANA_HOME to the unpacked Grafana distribution")
    if not (DATA.parent / "engine").exists():
        raise SystemExit("Start the lab with ./dg up first")
    os.umask(0o077)
    DATA.mkdir(mode=0o700, exist_ok=True)
    grafana_home = Path(os.environ["DG_GRAFANA_HOME"]).resolve(strict=True)
    if not (grafana_home / "conf/defaults.ini").exists():
        raise SystemExit("Grafana home missing conf/defaults.ini")
    (DATA / "prometheus.yml").write_text(
        (OPS / "prometheus.yml")
        .read_text()
        .replace("dashboard:8000", "127.0.0.1:17420")
        .replace("5s", "1s")
        .replace("3s", "800ms")
    )
    for part in ("alerting", "plugins", "notifiers", "access-control"):
        (DATA / "provisioning" / part).mkdir(parents=True, exist_ok=True)
    (DATA / "plugins").mkdir(exist_ok=True)
    for part in ("dashboards", "datasources"):
        path = DATA / "provisioning" / part
        path.mkdir(parents=True, exist_ok=True)
        source = (OPS / "grafana/provisioning" / part / "lab.yaml").read_text()
        (path / "lab.yaml").write_text(
            source.replace("http://prometheus:9090", "http://127.0.0.1:17427")
            .replace("/var/lib/dg", str(OPS / "grafana/dashboards"))
            .replace("5s", "1s")
        )
    settings = {
        "GF_SERVER_HTTP_ADDR": "127.0.0.1",
        "GF_SERVER_HTTP_PORT": "17426",
        "GF_PATHS_PROVISIONING": str(DATA / "provisioning"),
        "GF_PATHS_DATA": str(DATA / "grafana"),
        "GF_PATHS_LOGS": str(DATA / "logs"),
        "GF_PATHS_PLUGINS": str(DATA / "plugins"),
        "GF_SECURITY_DISABLE_INITIAL_ADMIN_CREATION": "true",
        "GF_AUTH_ANONYMOUS_ENABLED": "true",
        "GF_AUTH_ANONYMOUS_ORG_ROLE": "Viewer",
        "GF_AUTH_DISABLE_LOGIN_FORM": "true",
        "GF_USERS_ALLOW_SIGN_UP": "false",
        "GF_ANALYTICS_REPORTING_ENABLED": "false",
        "GF_ANALYTICS_CHECK_FOR_UPDATES": "false",
        "GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES": "false",
        "GF_PLUGINS_PREINSTALL_DISABLED": "true",
        "GF_PLUGINS_PUBLIC_KEY_RETRIEVAL_DISABLED": "true",
        "GF_NEWS_NEWS_FEED_ENABLED": "false",
        "GF_LOG_LEVEL": "warn",
        "GF_DASHBOARDS_MIN_REFRESH_INTERVAL": "1s",
    }
    children = []
    signal.signal(signal.SIGTERM, stop)
    try:
        for args in (
            [
                "prometheus",
                "--config.file=" + str(DATA / "prometheus.yml"),
                "--storage.tsdb.path=" + str(DATA / "prometheus"),
                "--web.listen-address=127.0.0.1:17427",
                "--storage.tsdb.retention.time=24h",
                "--storage.tsdb.retention.size=150MB",
            ],
            ["grafana", "server", "--homepath", str(grafana_home)],
        ):
            with (DATA / (args[0] + ".log")).open("ab") as log:
                children.append(
                    subprocess.Popen(
                        args,
                        cwd=DATA,
                        env={
                            "PATH": os.environ["PATH"],
                            "HOME": str(DATA),
                            "LANG": "C.UTF-8",
                            **settings,
                        },
                        stdout=log,
                        stderr=log,
                    )
                )
        print(
            "Grafana: http://127.0.0.1:17426/d/deployguard-lab · Prometheus: http://127.0.0.1:17427",
            flush=True,
        )
        while all(c.poll() is None for c in children):
            time.sleep(1)
        print("Metrics process exited. Check private local logs.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for c in children:
            if c.poll() is None:
                c.terminate()
                c.wait(timeout=15)


if __name__ == "__main__":
    sys.exit(serve())
