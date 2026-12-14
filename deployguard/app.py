"""The fixed, read-only orders service. No management methods."""

import os
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi import Path as Param
from fastapi.responses import HTMLResponse, JSONResponse
from psycopg.rows import dict_row

app = FastAPI(title="Orders · demo", docs_url=None, redoc_url=None)
VERSION = os.environ.get("DG_VERSION", "v1")
if VERSION not in ("v1", "v2", "broken"):
    raise RuntimeError("Unknown release")


def reader():
    return psycopg.connect(
        host=os.environ.get("DG_DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DG_DB_PORT", "17425")),
        user="dg_reader",
        dbname="dg_orders",
        password=Path(os.environ["DG_READER_FILE"]).read_text().strip(),
        connect_timeout=2,
        options="-c statement_timeout=1500 -c default_transaction_read_only=on",
        row_factory=dict_row,
    )


def order(conn, order_id):
    return conn.execute("SELECT id,sku,cents FROM orders WHERE id=%s", (order_id,)).fetchone()


@app.exception_handler(psycopg.Error)
async def unavailable(request, exc):
    return JSONResponse({"status": "database-unavailable"}, status_code=503)


@app.get("/healthz")
def health():
    if VERSION == "broken":
        return JSONResponse({"version": VERSION, "status": "rehearsal-failure"}, status_code=503)
    with reader() as conn:
        row = conn.execute("SELECT version FROM lab_schema WHERE singleton").fetchone()
        ok = bool(row and row["version"] == 1 and order(conn, 1))
    ok = ok and (Path(os.environ["DG_FILES"]) / "catalog.json").is_file()
    return JSONResponse(
        {"version": VERSION, "status": "ok" if ok else "not-ready"}, status_code=200 if ok else 503
    )


@app.get("/orders")
def orders(limit: int = Query(default=10, ge=1, le=50)):
    with reader() as conn:
        return conn.execute("SELECT id,sku,cents FROM orders ORDER BY id LIMIT %s", (limit,)).fetchall()


@app.get("/orders/{order_id}")
def get_order(order_id: int = Param(ge=1, le=2_147_483_647)):
    with reader() as conn:
        result = order(conn, order_id)
    if not result:
        raise HTTPException(404, "order-not-found")
    return result


@app.get("/", response_class=HTMLResponse)
def index():
    with reader() as conn:
        data = conn.execute("SELECT id,sku,cents FROM orders ORDER BY id LIMIT 8").fetchall()
    rows = "".join(
        f"<tr><td>#{int(row['id']):05d}</td><td>SKU {int(row['sku']):02d}</td><td>{int(row['cents']) / 100:.2f}</td></tr>"
        for row in data
    )
    total = sum(int(row["cents"]) for row in data) / 100
    summary = f"<p>Показано: {len(data)} · Сумма: {total:.2f} ₽</p>" if VERSION == "v2" else ""
    return HTMLResponse(
        f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>DG / Orders · {VERSION}</title>
<style>body{{max-width:640px;margin:8vh auto;color:#263544;background:#f5f7f9;font:16px system-ui;padding:20px}}
h1{{letter-spacing:-1px}}table{{width:100%;border-collapse:collapse;text-align:left;background:white}}
td,th{{padding:14px;border-bottom:1px solid #dde5eb}}th{{color:#66789a}}td:last-child{{font-variant-numeric:tabular-nums}}
small{{color:#066d58}}a{{color:#294bd7}}</style>
<small>DEPLOYGUARD / DEMО / {VERSION}</small><h1>Заказы · {VERSION}</h1>
<p>Тестовые данные · Только чтение</p>{summary}
<table><thead><tr><th>Номер</th><th>Товар</th><th>Сумма, ₽</th></tr></thead><tbody>{rows}</tbody></table>
<p><a href="/orders">JSON</a> · <a href="/healthz">Состояние</a></p></html>""",
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
        },
    )
