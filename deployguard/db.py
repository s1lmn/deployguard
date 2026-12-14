"""PostgreSQL on loopback. Native and Compose share schema and reader permissions."""

import os
import re
import subprocess
import time
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from .core import MODE, PORTS, PRIVATE, ROOT, GuardError, compose, run, sha

PG = PRIVATE / "pg"
DATABASE = "dg_orders"


def owner(name=DATABASE, *, autocommit=False):
    if not re.fullmatch(r"postgres|dg_orders|dg_drill_[0-9]{19}", name):
        raise GuardError("Unknown lab database")
    return psycopg.connect(
        host="127.0.0.1",
        port=PORTS["db"],
        user="dg_owner",
        dbname=name,
        connect_timeout=2,
        password=(PRIVATE / "db").read_text().strip(),
        options="-c statement_timeout=30000 -c lock_timeout=2000",
        autocommit=autocommit,
    )


def running():
    try:
        with owner("postgres") as conn:
            return conn.execute("SELECT 1").fetchone() == (1,)
    except (OSError, psycopg.Error):
        return False


def start():
    if MODE == "compose":
        try:
            compose("up", "-d", "--wait", "--wait-timeout", "60", "db", timeout=300)
        except (OSError, subprocess.SubprocessError):
            raise GuardError("Compose could not start a healthy PostgreSQL container") from None
    elif not running():
        if not (PG / "PG_VERSION").exists():
            run(
                [
                    "initdb",
                    "--username=dg_owner",
                    "--pwfile",
                    PRIVATE / "db",
                    "-D",
                    PG,
                    "--auth=scram-sha-256",
                    "--encoding=UTF8",
                    "--no-locale",
                ]
            )
        run(
            [
                "pg_ctl",
                "-D",
                PG,
                "-l",
                PRIVATE / "database.log",
                "-w",
                "-t",
                "20",
                "-o",
                f"-p {PORTS['db']} -h 127.0.0.1 -c unix_socket_directories='' -c jit=off",
                "start",
            ]
        )
    for _ in range(50):
        if running():
            break
        time.sleep(0.2)
    else:
        raise GuardError(
            "PostgreSQL container started but local port or owner login failed"
            if MODE == "compose"
            else "PostgreSQL did not become ready"
        )


def migrate():
    with owner("postgres", autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname='dg_orders'").fetchone():
            conn.execute("CREATE DATABASE dg_orders")
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='dg_reader'").fetchone():
            reader = (PRIVATE / "reader").read_text().strip()
            conn.execute(sql.SQL("CREATE ROLE dg_reader LOGIN PASSWORD {}").format(sql.Literal(reader)))
        conn.execute("REVOKE ALL ON DATABASE dg_orders FROM PUBLIC")
        conn.execute("GRANT CONNECT ON DATABASE dg_orders TO dg_reader")
    with owner() as conn:
        if conn.execute("SELECT to_regclass('public.lab_schema')").fetchone()[0] and schema(conn) != 1:
            raise GuardError("Schema not compatible with P0")
        conn.execute((ROOT / "ops/schema.sql").read_text())
    with read_db(DATABASE) as conn:
        if not conn.execute("SELECT 1 FROM orders LIMIT 1").fetchone():
            raise GuardError("Missing demo data")


def read_db(name):
    return psycopg.connect(
        host="127.0.0.1",
        port=PORTS["db"],
        user="dg_reader",
        dbname=name,
        password=(PRIVATE / "reader").read_text().strip(),
        connect_timeout=2,
        row_factory=dict_row,
        options="-c statement_timeout=3000 -c default_transaction_read_only=on",
    )


def schema(conn) -> int:
    return int(conn.execute("SELECT version FROM lab_schema WHERE singleton").fetchone()[0])


def current_schema():
    with owner() as conn:
        return schema(conn)


def content(conn):
    rows = conn.execute("SELECT id,sku,cents FROM orders ORDER BY id").fetchall()
    digest = sha("".join(f"{i}|{s}|{c}\n" for i, s, c in rows).encode())
    return len(rows), digest


def dump_command(args, stdin=None):
    if MODE == "compose":
        result = compose(
            "exec", "-T", "db", args[0], "-U", "dg_owner", *args[1:], stdin=stdin, timeout=300
        )
    else:
        result = run(
            [
                args[0],
                "-h",
                "127.0.0.1",
                "-p",
                str(PORTS["db"]),
                "-U",
                "dg_owner",
                "--no-password",
                *args[1:],
            ],
            env={**os.environ, "PGPASSFILE": str(PRIVATE / "pgpass")},
            stdin=stdin,
            timeout=300,
        )
    return result.stdout


def dump():
    with owner() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snapshot = conn.execute("SELECT pg_export_snapshot()").fetchone()[0]
        rows, digest = content(conn)
        archive = dump_command(
            ["pg_dump", "-Fc", "--no-privileges", "--no-owner", "--snapshot", snapshot, "-d", DATABASE]
        )
    return rows, digest, archive


@contextmanager
def restore_database(backup_id, dump_bytes):
    if not re.fullmatch("b[0-9]{19}", backup_id):
        raise GuardError("Invalid drill id")
    isolated = "dg_drill_" + backup_id[1:]
    quoted = sql.Identifier(isolated)
    with owner("postgres", autocommit=True) as conn:
        # CREATE must succeed before the matching DROP can be reached.
        conn.execute(sql.SQL("CREATE DATABASE {} WITH TEMPLATE template0").format(quoted))
        try:
            conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(quoted))
            dump_command(
                [
                    "pg_restore",
                    "--no-owner",
                    "--no-privileges",
                    "--exit-on-error",
                    "--single-transaction",
                    "-d",
                    isolated,
                ],
                dump_bytes,
            )
            conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO dg_reader").format(quoted))
            with owner(isolated) as db:
                db.execute("GRANT USAGE ON SCHEMA public TO dg_reader")
                db.execute("GRANT SELECT ON orders,lab_schema TO dg_reader")
            yield isolated
        finally:
            conn.execute(sql.SQL("DROP DATABASE {}").format(quoted))
