"""Two tightly bounded lab runtimes: local processes and a fixed Compose project."""

import http.client
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import psutil

from . import db
from .core import (
    EXPORT,
    FILES,
    MODE,
    NGINX,
    PORTS,
    PRIVATE,
    ROOT,
    VERSIONS,
    GuardError,
    compose,
    run,
    write,
)
from .schema import Report


def request(service, path="/healthz", timeout=1):
    """No external URL input, proxy settings or redirects. Responses are bounded."""
    conn = http.client.HTTPConnection("127.0.0.1", PORTS[service], timeout=timeout)
    try:
        conn.request("GET", path, headers={"Connection": "close", "Host": "localhost"})
        response = conn.getresponse()
        return response.status, response.read(64 * 1024)
    except (OSError, http.client.HTTPException):
        return 0, b""
    finally:
        conn.close()


def health(service):
    status, body = request(service)
    if status != 200:
        return None
    try:
        obj = json.loads(body)
        if obj.get("status") == "ok" and obj.get("version") in ("v1", "v2"):
            return obj["version"]
    except (TypeError, ValueError, AttributeError):
        pass
    return None


def ready(service, version):
    if health(service) != version:
        return False
    status, body = request(service, "/orders/1")
    status_page, page = request(service, "/")
    try:
        return (
            status == 200
            and json.loads(body) == {"id": 1, "sku": 2, "cents": 113}
            and status_page == 200
            and f"Заказы · {version}".encode() in page
        )
    except (TypeError, ValueError):
        return False


def wait_for(fn, seconds=8):
    until = time.monotonic() + seconds
    while True:
        if fn():
            return True
        if time.monotonic() >= until:
            return False
        time.sleep(0.08)


def proc(service):
    try:
        meta = json.loads((PRIVATE / f"{service}.pid.json").read_text())
        p = psutil.Process(meta["pid"])
        if (
            p.create_time() == meta["created"]
            and p.status() != psutil.STATUS_ZOMBIE
            and p.uids().real == os.getuid()
            and p.cwd() == str(ROOT)
            and p.cmdline() == meta["argv"]
        ):
            return p
    except (psutil.Error, OSError, KeyError, ValueError):
        pass
    return None


def start_web(service):
    if service not in (*VERSIONS, "dashboard"):
        raise GuardError("Unknown service")
    if MODE == "compose":
        compose("up", "-d", "--no-deps", "--no-build", service)
        return
    if proc(service):
        return
    is_ui = service == "dashboard"
    module = "dashboard" if is_ui else "app"
    env = {"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
    if is_ui:
        env["DG_REPORT"] = str(EXPORT / "report.json")
    else:
        env.update(DG_READER_FILE=str(PRIVATE / "reader"), DG_FILES=str(FILES), DG_VERSION=service)
    args = [
        sys.executable,
        "-m",
        "uvicorn",
        f"deployguard.{module}:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(PORTS[service]),
        "--no-access-log",
        "--no-server-header",
        "--no-proxy-headers",
        "--limit-concurrency",
        "32",
        "--timeout-keep-alive",
        "3",
    ]
    with (PRIVATE / f"{service}.log").open("ab") as log:
        child = subprocess.Popen(
            args,
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    write(
        PRIVATE / f"{service}.pid.json",
        json.dumps({"pid": child.pid, "created": psutil.Process(child.pid).create_time(), "argv": args}),
    )


def stop_web(service):
    if service not in (*VERSIONS, "dashboard"):
        raise GuardError("Unknown service")
    if MODE == "compose":
        compose("stop", "-t", "5", service)
        return
    p = proc(service)
    if p:
        p.terminate()
        try:
            p.wait(6)
        except psutil.TimeoutExpired:
            raise GuardError("Service did not stop cleanly") from None


def edge_config(version):
    if version not in (None, "v1", "v2"):
        raise GuardError("Only healthy release slots may be routed")
    native = MODE == "native"
    endpoint = f"127.0.0.1:{PORTS['edge']}" if native else "8080"
    target = "return 503;"
    if version:
        address = f"127.0.0.1:{PORTS[version]}" if native else f"{version}:8000"
        target = f"proxy_pass http://{address};"
    return f"""worker_processes 1;
pid nginx.pid;
error_log stderr warn;
events {{ worker_connections 128; }}
http {{
    access_log off;
    server_tokens off;
    client_body_temp_path body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
    limit_req_zone $binary_remote_addr zone=demo:1m rate=50r/s;
    server {{
        listen {endpoint};
        client_max_body_size 1k;
        keepalive_timeout 3;
        limit_req zone=demo burst=30 nodelay;
        limit_req_status 429;
        location / {{
            limit_except GET {{ deny all; }}
            proxy_connect_timeout 1s;
            proxy_read_timeout 3s;
            proxy_set_header Host localhost;
            proxy_set_header Connection close;
            {target}
        }}
    }}
}}
"""


def nginx(*args):
    if MODE == "compose":
        return compose("exec", "-T", "edge", "nginx", "-p", "/tmp/", "-c", "/etc/dg/nginx.conf", *args)
    with (PRIVATE / "edge.log").open("ab") as log:
        return subprocess.run(
            ["nginx", "-p", str(NGINX) + "/", "-c", "nginx.conf", *args],
            check=True,
            stdout=log,
            stderr=log,
            timeout=10,
        )


def route(version):
    path = NGINX / "nginx.conf"
    existing = path.read_bytes()
    write(path, edge_config(version), 0o644)
    try:
        nginx("-t")
        nginx("-s", "reload")
    except Exception:
        write(path, existing, 0o644)
        raise


def up(r: Report):
    db.start()
    db.migrate()
    if MODE == "compose":
        compose("build", "v1", "v2", "broken", "dashboard", timeout=900)
    for service in ("dashboard", "v1", "v2"):
        start_web(service)
    if not wait_for(lambda: request("dashboard", "/")[0] == 200, 20):
        raise GuardError("Dashboard did not start")
    for version in ("v1", "v2"):
        if not wait_for(lambda v=version: ready(v, v), 15):
            raise GuardError("Application slot failed readiness")
    path = NGINX / "nginx.conf"
    if not path.exists():
        write(path, edge_config(r.active), 0o644)
    if path.read_text() != edge_config(r.active):
        raise GuardError("Edge config differs from ledger; reconcile before continuing")
    if MODE == "compose":
        compose("up", "-d", "--no-deps", "edge", timeout=300)
    elif not edge_running():
        nginx("-t")
        nginx()
    if not wait_for(lambda: health("edge") == r.active if r.active else request("edge")[0] == 503, 15):
        raise GuardError("Reverse proxy is not ready")


def edge_running():
    try:
        pid = int((NGINX / "nginx.pid").read_text())
        p = psutil.Process(pid)
        return (
            p.uids().real == os.getuid() and p.name() == "nginx" and str(NGINX) in " ".join(p.cmdline())
        )
    except (OSError, ValueError, psutil.Error):
        return False


def service_status():
    if MODE == "compose":
        try:
            result = compose("ps", "--services", "--filter", "status=running", timeout=4)
            running = set(result.stdout.decode().splitlines())
        except (OSError, subprocess.SubprocessError):
            running = set()
        return {s: s in running for s in PORTS}
    return {
        s: edge_running() if s == "edge" else db.running() if s == "db" else bool(proc(s)) for s in PORTS
    }


def image_digest(version):
    if MODE == "native":
        return None
    if version not in VERSIONS:
        raise GuardError("Unknown image")
    image = f"deployguard/orders:{version}-1.0.0"
    expected = run(["docker", "image", "inspect", "--format", "{{.Id}}", image]).stdout.decode().strip()
    cid = compose("ps", "-q", version).stdout.decode().strip()
    if not re.fullmatch(r"[0-9a-f]{12,64}", cid):
        raise GuardError("No running Compose slot")
    actual = run(["docker", "inspect", "--format", "{{.Image}}", cid]).stdout.decode().strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected) or actual != expected:
        raise GuardError("Image id differs from built artifact")
    return expected[7:]


def down():
    if MODE == "compose":
        compose("--profile", "metrics", "down", "--timeout", "8")
        return
    if edge_running():
        nginx("-s", "quit")
    for service in ("dashboard", *VERSIONS):
        stop_web(service)
    if db.running():
        run(["pg_ctl", "-D", db.PG, "-w", "-t", "20", "-m", "fast", "stop"])


def reset_demo():
    # Never delete data. An explicit reset only archives a stopped native checkout.
    if MODE != "native":
        raise GuardError("Use a separate checkout and project for a fresh Compose lab")
    if any(service_status().values()):
        raise GuardError("Stop the lab first")
    source = PRIVATE.parent
    if not (PRIVATE / "engine").is_file() or (PRIVATE / "engine").read_text() != "native":
        raise GuardError("Native demo marker missing")
    destination = ROOT / f".deployguard-retired-{time.time_ns()}"
    source.rename(destination)
    return Path(destination.name)
