"""Bounded checks for an already-running private exercise (no arbitrary URLs)."""

import os
from unittest.mock import patch

from deployguard import backup, core, db, monitor, release, runtime


def run():
    with core.locked():
        r = core.load()
        assert r.active == "v1" and runtime.ready("edge", "v1")
        assert len(r.drills) > 0 and r.drills[-1].checksums
        source = core.REPORT.read_bytes()
        for name in ("db", "reader", "archive"):
            assert (core.PRIVATE / name).read_bytes() not in source
        with db.owner() as conn:
            original = db.content(conn)
            assert not conn.execute(
                "SELECT datname FROM pg_database WHERE datname LIKE 'dg_drill_%'"
            ).fetchall()
        db.migrate()
        with db.owner() as conn:
            assert db.content(conn) == original
        with db.read_db(db.DATABASE) as conn:
            grants = conn.execute("""SELECT has_table_privilege('orders','SELECT') can_read,
              has_table_privilege('orders','INSERT') can_insert,has_table_privilege('orders','UPDATE') can_update,
              has_table_privilege('orders','DELETE') can_delete""").fetchone()
            assert grants == dict(can_read=True, can_insert=False, can_update=False, can_delete=False)
        assert runtime.request("edge", "/orders/2000000")[0] == 404
        assert runtime.request("edge", "/orders?limit=51")[0] == 422
        assert runtime.request("edge", "/orders?limit=10")[0] == 200
        print(
            "DB: repeat migration stable, permission catalog SELECT-only, bounded requests, no drill DB remains"
        )
        valid = [b for b in r.backups if b.verify == "ok"]
        assert len(valid) >= 2
        old, new = valid[-2:]
        data = backup.location(new).read_bytes()
        assert b"PGDMP" not in data and b"receipt.txt" not in data
        # Only the newest disposable fixture is touched. Restore its original bytes in finally.
        try:
            core.write(backup.location(new), data[:-1])
            assert not backup.verify(new)
            try:
                backup.retain(r, keep=1)
            except core.GuardError:
                pass
            else:
                raise AssertionError("Retention should refuse unverified archives")
            assert backup.location(old).exists() and backup.verify(old)
            # A corrupt newest file may hide a good, but older, recovery point.
            plan = backup.recovery_plan(r, max_age=600)
            assert plan["fallback"] and plan["proposed"] == old.id
            try:
                backup.drill(r)
            except core.GuardError:
                assert r.drills[-1].backup == new.id and not r.drills[-1].success
            else:
                raise AssertionError("Never silently fall back to a different snapshot")
            prior = backup.drill(r, backup_id=old.id, max_age=600)
            assert prior.success and prior.checksums and prior.isolated and prior.read_test
            assert prior.rows == 10_000 and prior.files == 2 and prior.backup == old.id
            with db.owner() as conn:
                assert db.content(conn) == original
                assert not conn.execute(
                    "SELECT datname FROM pg_database WHERE datname LIKE 'dg_drill_%'"
                ).fetchall()
            assert backup.location(new).read_bytes() == data[:-1]
            print("Recovery: no silent fallback, explicit older copy restored; source and files intact")
        finally:
            core.write(backup.location(new), data)
            assert backup.verify(new)
            core.save(r)
        print(
            "Backup: truncated fixture detected, retention refused, previous archive and repaired fixture verified"
        )
        with patch.dict(os.environ, DG_MIN_FREE_MB="999999999"):
            assert monitor.disk_check(r.samples[-1].free_mb, 1).level == "warning"
        assert runtime.ready("edge", "v1")
        # Test a schema mismatch in the isolated synthetic database only.
        with db.owner() as conn:
            assert db.schema(conn) == 1
            conn.execute("UPDATE lab_schema SET version=2 WHERE singleton")
        try:
            blocked = release.deploy(r, rollback=True)
            assert blocked.reason == "incompatible" and r.active == "v1"
        finally:
            with db.owner() as conn:
                conn.execute("UPDATE lab_schema SET version=1 WHERE singleton AND version=2")
        assert runtime.ready("edge", "v1")
        print("Rollback: staged schema v2 blocked, v1 route unchanged, test fixture restored")
        with db.owner() as conn:
            assert db.content(conn) == original
        print("Evidence: no local key value exported, low-space warning tested via adjusted floor")


if __name__ == "__main__":
    run()
