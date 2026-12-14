"""No network, Docker, writable host configuration or external credentials."""

import ast
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import yaml
from pydantic import ValidationError

from deployguard import dashboard, monitor, release, runtime
from deployguard.cli import parser
from deployguard.core import ROOT, GuardError
from deployguard.schema import Report

SAMPLE = ROOT / "evidence/report.json"


def sample():
    return Report.model_validate_json(SAMPLE.read_bytes())


def stamp(offset):
    return (
        (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=offset))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


class Gates(unittest.TestCase):
    def test_version_list_is_closed(self):
        for version in ("v1", "v2", "broken"):
            self.assertEqual(parser().parse_args(["deploy", version]).version, version)
        with self.assertRaises(GuardError):
            release.manifest("v4")
        with self.assertRaises(GuardError):
            runtime.edge_config("broken")

    def test_previous_success_not_last_attempt(self):
        r = sample()
        r.active = "v2"
        r.deployments = r.deployments[:4]
        self.assertEqual(release.previous(r), "v1")

    def test_schema_blocks_rollback_before_switch(self):
        r = sample()
        r.active = "v2"
        r.deployments = r.deployments[:4]
        with (
            patch.object(runtime, "start_web"),
            patch.object(runtime, "wait_for", return_value=True),
            patch.object(release, "manifest", return_value=r.releases[0]),
            patch.object(release.db, "current_schema", return_value=2),
            patch.object(release, "save"),
            patch.object(release, "journal"),
            patch.object(release, "measure_switch") as switch,
            tempfile.TemporaryDirectory() as tmp,
            patch.object(release, "PENDING", Path(tmp) / "pending"),
        ):
            result = release.deploy(r, rollback=True)
        switch.assert_not_called()
        self.assertEqual((result.status, result.reason, r.active), ("blocked", "incompatible", "v2"))

    def test_pending_switch_must_be_reconciled(self):
        with patch.object(release, "PENDING", SAMPLE), self.assertRaisesRegex(GuardError, "reconcile"):
            release.deploy(sample(), "v2")

    def test_alert_grace_cooldown_and_recovery(self):
        state: dict[str, object] = {}
        events = []
        for second, ok in [
            (0, False),
            (5, False),
            (10, False),
            (39, False),
            (40, False),
            (45, True),
            (50, True),
        ]:
            state, event = monitor.transition(state, ok, stamp(second), grace=6, cooldown=30)
            if event:
                events.append((event.event, event.duration_s))
        self.assertEqual(events, [("opened", 10.0), ("reminder", 40.0), ("recovered", 45.0)])

    def test_transient_failure_stays_quiet(self):
        state, event = monitor.transition({}, False, stamp(0), grace=0, cooldown=60)
        self.assertIsNone(event)
        state, event = monitor.transition(state, True, stamp(1), grace=0, cooldown=60)
        self.assertEqual((state, event), ({}, None))

    def test_disk_warning_without_filling_a_disk(self):
        with patch.dict("os.environ", DG_MIN_FREE_MB="512"):
            self.assertEqual(monitor.disk_check(511, 55).level, "warning")
            self.assertEqual(monitor.disk_check(1024, 90).level, "warning")
            self.assertEqual(monitor.disk_check(63, 5).level, "critical")
            self.assertEqual(monitor.disk_check(1024, 70).level, "ok")

    def test_report_rejects_unknown_fields_and_free_text(self):
        original = json.loads(SAMPLE.read_bytes())
        for key, value in [("unexpected", "sample"), ("active", "unlisted")]:
            with self.assertRaises(ValidationError):
                Report.model_validate({**original, key: value})
        original["releases"][0]["env_ref"] = "invalid"
        with self.assertRaises(ValidationError):
            Report.model_validate(original)

    def test_packaging_boundary(self):
        config = yaml.safe_load((ROOT / "compose.yaml").read_text())
        viewer = config["services"]["dashboard"]
        self.assertNotIn("volumes", viewer)
        self.assertNotIn("secrets", viewer)
        self.assertIn("ALL", viewer["cap_drop"])
        self.assertTrue(viewer["read_only"])
        bridge = config["networks"]["report"]["driver_opts"]
        self.assertEqual(bridge["com.docker.network.bridge.host_binding_ipv4"], "127.0.0.1")
        self.assertEqual(bridge["com.docker.network.bridge.enable_ip_masquerade"], "false")
        lab = yaml.safe_load((ROOT / "ops/compose.lab.yaml").read_text())
        reader = lab["services"]["dashboard"]
        self.assertEqual(reader["networks"], ["reports"])
        self.assertNotIn("reports", lab["services"]["db"]["networks"])
        for network in lab["networks"].values():
            self.assertEqual(network["driver_opts"], bridge)
        self.assertEqual(reader["volumes"], ["../.deployguard/public:/reports:ro"])
        self.assertNotIn("secrets", reader)
        self.assertNotIn("docker.sock", json.dumps(lab))
        self.assertIn("USER 10001:10001", (ROOT / "Dockerfile").read_text())
        for service in lab["services"].values():
            for port in service.get("ports", []):
                self.assertTrue(port.startswith("127.0.0.1:"))
            if not service.get("build"):
                self.assertIn("@sha256:", service["image"])

    def test_viewer_dependencies(self):
        for file in ("dashboard.py", "schema.py", "__init__.py"):
            tree = ast.parse((ROOT / "deployguard" / file).read_text())
            names: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.update(alias.name.partition(".")[0] for alias in node.names)
                if isinstance(node, ast.ImportFrom):
                    names.add((node.module or "").partition(".")[0])
            self.assertFalse(
                names.intersection(
                    {
                        "docker",
                        "psycopg",
                        "subprocess",
                        "socket",
                        "runtime",
                        "core",
                        "release",
                        "backup",
                        "db",
                    }
                )
            )


class Viewer(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        dashboard.visits.clear()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=dashboard.app), base_url="http://lab"
        )

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_declared_routes_get_only(self):
        expected = {
            "/",
            "/ui.css",
            "/ui.js",
            "/logo.svg",
            "/report.json",
            "/metrics",
            "/openapi.json",
            "/releases",
            "/deployments",
            "/health-summary",
            "/incidents",
            "/backups",
            "/restore-drills",
            "/audit-report",
        }
        actual = {getattr(r, "path", None) for r in dashboard.app.routes}
        self.assertSetEqual(expected, actual)
        for url in expected:
            result = await self.client.get(url)
            self.assertEqual(result.status_code, 200, url)
            self.assertEqual(result.headers["X-Frame-Options"], "DENY")
            self.assertEqual((await self.client.post(url)).status_code, 405)
        spec = (await self.client.get("/openapi.json")).json()
        self.assertTrue(all(set(methods) == {"get"} for methods in spec["paths"].values()))
        self.assertEqual((await self.client.get("/report.json")).json(), json.loads(SAMPLE.read_bytes()))

    async def test_limits_and_invalid_snapshot(self):
        self.assertEqual(
            (await self.client.get("/report.json", params={"test": "example"})).status_code, 400
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "report.json"
            path.write_text('{"invalid":"invalid-input"}')
            with patch.object(dashboard, "SOURCE", path):
                result = await self.client.get("/report.json")
                self.assertEqual(result.status_code, 503)
                self.assertNotIn("invalid-input", result.text)
        dashboard.visits.clear()
        with patch.object(dashboard, "time", unittest.mock.Mock(monotonic=lambda: 1)):
            for _ in range(75):
                self.assertEqual((await self.client.get("/metrics")).status_code, 200)
            result = await self.client.get("/metrics")
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.headers["retry-after"], "1")


if __name__ == "__main__":
    unittest.main()
