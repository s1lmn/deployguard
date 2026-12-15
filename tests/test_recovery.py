"""No database or service needed for the decision and refusal cases."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from deployguard import backup, cli, core, monitor
from tests.test_controls import sample, stamp


class Recovery(unittest.TestCase):
    def setUp(self):
        self.report = sample()
        self.prev, self.latest = sorted(self.report.backups, key=lambda b: b.id)[-2:]
        self.prev.at = stamp(20)
        self.latest.at = stamp(95)
        self.report.backups = [self.latest, self.prev]
        self.enterContext(patch.object(backup.time, "time", return_value=core.epoch(stamp(100))))
        self.enterContext(patch.object(backup, "journal"))
        self.enterContext(patch.object(cli, "journal"))
        self.enterContext(patch.object(backup, "save"))
        self.enterContext(patch.object(backup, "unseal", return_value=(b"dump", {})))
        self.checked = self.enterContext(patch.object(backup, "verify", return_value=True))
        self.restore = self.enterContext(patch.object(backup.db, "restore_database"))

    def tearDown(self):
        self.restore.assert_not_called()

    def plan(self, limit):
        args = cli.parser().parse_args(["drill", "--plan", "--max-age", str(limit)])
        with redirect_stdout(io.StringIO()) as output:
            code = cli.perform(self.report, args)
        return code, json.loads(output.getvalue())

    def test_select_latest_on_valid_boundary(self):
        code, result = self.plan(5)
        self.assertEqual((code, result["proposed"], result["fallback"]), (0, self.latest.id, False))
        self.assertEqual(self.checked.call_count, 2)

    def test_failed_latest_out_of_budget_then_explicit_fallback(self):
        self.checked.side_effect = lambda b: b.id == self.prev.id
        code, blocked = self.plan(79)
        self.assertEqual((code, blocked["proposed"]), (2, None))
        self.assertEqual([x["state"] for x in blocked["candidates"]], ["invalid", "too_old"])
        code, allowed = self.plan(80)
        self.assertEqual((code, allowed["proposed"], allowed["fallback"]), (0, self.prev.id, True))
        with self.assertRaises(core.GuardError):
            backup.drill(self.report)
        self.assertFalse(self.report.drills[-1].success)
        self.assertEqual(self.report.drills[-1].backup, self.latest.id)

    def test_plan_is_not_authority_and_actual_restore_rechecks_age(self):
        self.assertEqual(self.plan(5)[1]["proposed"], self.latest.id)
        self.latest.at = stamp(94)
        with self.assertRaisesRegex(core.GuardError, "window"):
            backup.drill(self.report, backup_id=self.latest.id, max_age=5)
        self.assertFalse(self.report.drills[-1].success)

    def test_expired_unknown_future_and_ambiguous_never_restore(self):
        self.prev.verify = "expired"
        self.latest.at = stamp(101)
        code, result = self.plan(500)
        self.assertEqual((code, result["proposed"]), (2, None))
        self.assertEqual([x["state"] for x in result["candidates"]], ["future"])
        for target in (self.prev.id, "b" + "0" * 19):
            with self.assertRaisesRegex(core.GuardError, "matching"):
                backup.drill(self.report, backup_id=target, max_age=500)
        self.report.backups.append(self.latest)
        with self.assertRaisesRegex(core.GuardError, "Ambiguous"):
            self.plan(500)

    def test_retention_and_audit_refuse_ambiguous_or_future_catalog(self):
        for fault in ("duplicate", "expired_alias", "future", "chronology"):
            with self.subTest(fault=fault), patch.object(backup, "location") as location:
                report = self.report.model_copy(deep=True)
                latest = report.backups[0]
                if fault == "future":
                    latest.at = stamp(101)
                elif fault == "chronology":
                    latest.at = stamp(19)
                else:
                    alias = latest.model_copy(deep=True)
                    if fault == "expired_alias":
                        alias.verify = "expired"
                    report.backups.append(alias)
                with self.assertRaises(core.GuardError):
                    backup.retain(report, keep=1)
                location.assert_not_called()
                self.assertEqual(monitor.backup_finding(report).level, "critical")

    def test_retention_accepts_valid_catalog_and_reports_suspect_older_file(self):
        self.prev.verify = self.latest.verify = "ok"
        self.assertEqual(monitor.backup_finding(self.report).level, "ok")
        self.prev.verify = "invalid"
        self.assertEqual(monitor.backup_finding(self.report).level, "warning")
        self.prev.verify = "ok"
        with patch.object(backup, "location") as location:
            self.assertEqual(backup.retain(self.report, keep=1), 1)
            location.assert_called_once_with(self.prev)
            location.return_value.unlink.assert_called_once()
        self.assertEqual(self.prev.verify, "expired")
        self.assertEqual(monitor.backup_finding(self.report).level, "ok")

    def test_missing_catalog_never_rotates_existing_local_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "synthetic.dgenc"
            archive.write_bytes(b"fixture")
            with patch.multiple(core, PRIVATE=root, BACKUPS=root, REPORT=root / "report.json"):
                with self.assertRaisesRegex(core.GuardError, "catalog missing"):
                    core.initialise()
                self.assertEqual(list(root.iterdir()), [archive])

    def test_explicit_choice_always_needs_positive_age(self):
        for limit in (None, 0, -10):
            with self.assertRaisesRegex(core.GuardError, "positive"):
                backup.drill(self.report, backup_id=self.prev.id, max_age=limit)
        for args in (["--plan"], ["--plan", "--backup-id", self.latest.id, "--max-age", "5"]):
            with self.assertRaisesRegex(core.GuardError, "without"):
                cli.perform(self.report, cli.parser().parse_args(["drill", *args]))


if __name__ == "__main__":
    unittest.main()
