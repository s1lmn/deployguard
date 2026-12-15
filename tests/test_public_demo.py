"""Static exercise: compare all nine combinations with the real local planner."""

import json
import subprocess
import unittest
from unittest.mock import patch

from deployguard import backup, core
from tests.test_controls import sample, stamp


class PublicPolicy(unittest.TestCase):
    def test_decisions_match_python(self):
        script = """
        const {decide} = require('./public-demo/policy.js');
        const cases = [5, 15, 30].flatMap(n => ["ok","damaged","future"].map(x=>decide(n,x)));
        process.stdout.write(JSON.stringify(cases));
        """
        raw = subprocess.check_output(["node", "-e", script], cwd=core.ROOT, timeout=5)
        cases = json.loads(raw)
        self.assertEqual(len(cases), 9)
        for case in cases:
            with self.subTest(minutes=case["minutes"], condition=case["condition"]):
                r = sample()
                fixture = r.backups[0]
                r.backups = []
                clock = 14 * 3600 + 30 * 60
                ages = [-2 if case["condition"] == "future" else 2, 12, 24]
                for i, minutes in enumerate(ages):
                    meta = fixture.model_copy(deep=True)
                    meta.id = "b" + f"{3 - i:019}"
                    meta.at = stamp(clock - minutes * 60)
                    r.backups.append(meta)
                with (
                    patch.object(backup.time, "time", return_value=core.epoch(stamp(clock))),
                    patch.object(
                        backup, "verify", side_effect=[case["condition"] != "damaged", True, True]
                    ),
                    patch.object(backup.db, "restore_database") as restore,
                ):
                    result = backup.recovery_plan(r, case["minutes"] * 60)
                    restore.assert_not_called()
                self.assertEqual(case["fallback"], result["fallback"])
                for js, py in zip(case["candidates"], result["candidates"], strict=True):
                    self.assertEqual(js["time"], py["at"][11:16])
                    self.assertEqual(js["state"], py["state"])
                    self.assertEqual(js == case["proposed"], py["id"] == result["proposed"])

    def test_recorded_numbers_are_from_sanitized_evidence(self):
        evidence = core.ROOT / "evidence"
        events = [json.loads(line) for line in (evidence / "pipeline.jsonl").read_text().splitlines()]
        switch = next(event["entry"] for event in events if event["event"] == "promoted")
        self.assertEqual((switch["switch_ms"], switch["probes"], switch["failed_probes"]), (252.4, 8, 0))
        drills = json.loads((evidence / "recovery-window.json").read_text())["drills"]
        self.assertFalse(drills[-2]["success"])
        restored = drills[-1]
        self.assertTrue(restored["success"] and restored["isolated"] and restored["checksums"])
        self.assertEqual((restored["rows"], restored["files"], restored["rto_s"]), (10000, 2, 0.093))
