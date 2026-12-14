"""Chromium journeys against the exact dashboard URL printed by ./dg up."""

import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SCREEN = ROOT / "evidence/screenshots"
BASE = "http://127.0.0.1:17420"
ORDERS = "http://127.0.0.1:17421"


def run(capture=False, live=False):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("DG_CHROMIUM"))
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000}, accept_downloads=True, locale="ru-RU"
        )
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(8_000)

        def check_fit():
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.url

        def screenshot(name):
            if capture:
                SCREEN.mkdir(parents=True, exist_ok=True)
                old = page.viewport_size
                height = page.evaluate("document.body.scrollHeight")
                if old is not None and old["width"] > 700:
                    page.set_viewport_size({"width": old["width"], "height": max(height, old["height"])})
                page.screenshot(path=SCREEN / (name + ".png"), full_page=True)
                if old is not None:
                    page.set_viewport_size(old)

        page.goto(BASE)
        expect(page.locator("h1")).to_have_text("Обзор")
        expect(page.get_by_text("PostgreSQL")).to_be_visible()
        expect(page.locator("main button")).to_have_count(2)
        check_fit()
        screenshot("01-overview")
        page.get_by_text("Значения замеров").click()
        expect(page.locator("details[open] tbody tr").first).to_be_visible()
        page.locator("#lang").focus()
        page.keyboard.press("Enter")
        expect(page.locator("h1")).to_have_text("Overview")
        page.reload()
        expect(page.locator("h1")).to_have_text("Overview")
        page.locator("#lang").click()
        page.get_by_role("navigation").get_by_text("Релизы").click()
        expect(page.get_by_text("Отклонён").first).to_be_visible()
        expect(page.get_by_text("Ручной откат").first).to_be_visible()
        page.locator("details summary").first.click()
        check_fit()
        screenshot("02-releases")
        page.locator('nav a[href="#incidents"]').click()
        expect(page.get_by_text("Доступ восстановлен").first).to_be_visible()
        expect(page.get_by_text("Нет ответа от приложения").first).to_be_visible()
        page.locator('nav a[href="#backups"]').click()
        expect(page.get_by_text("Суммы SHA-256")).to_be_visible()
        page.locator("details summary").first.click()
        screenshot("03-recovery")
        page.locator('nav a[href="#audit"]').click()
        expect(page.get_by_text("Права")).to_be_visible()
        with page.expect_download() as first:
            page.locator(".download").click()
        payload = json.loads(first.value.path().read_bytes())
        assert payload["drills"][-1]["success"] is True
        assert payload["drills"][-1]["rows"] == 10_000
        assert payload["active"] == "v1"
        page.locator("#refresh").click()
        expect(page.locator("#refresh")).to_be_enabled()
        page.set_viewport_size({"width": 375, "height": 812})
        for section in ("audit", "incidents", "backups", "releases", "overview"):
            page.locator('nav a[href="#' + section + '"]').click()
            expect(page.locator("nav [aria-current]")).to_have_attribute("href", "#" + section)
            check_fit()
        screenshot("04-mobile")

        # UI states are controlled test fixtures, not production report evidence.
        def fail(route):
            route.fulfill(status=503, json={"detail": "snapshot-unavailable"})

        page.route("**/report.json", fail)
        page.locator("#refresh").click()
        expect(page.locator('[role="alert"]')).to_be_visible()
        page.unroute("**/report.json", fail)
        page.locator("#retry").click()
        expect(page.locator("h1")).to_have_text("Обзор")
        empty = {k: ([] if isinstance(v, list) else v) for k, v in payload.items()}
        empty["active"] = None
        page.route("**/report.json", lambda route: route.fulfill(status=200, json=empty))
        page.locator("#refresh").click()
        expect(page.locator(".empty").first).to_be_visible()
        if live:
            page.goto(ORDERS)
            expect(page.locator("h1")).to_have_text("Заказы · v1")
            expect(page.locator("tbody tr")).to_have_count(8)
            page.get_by_text("JSON").click()
            assert json.loads(page.locator("body").inner_text())[0]["id"] == 1
        assert not errors, errors
        browser.close()
        print(
            "Chromium: passed · desktop, 375 px, keyboard, RU/EN, five views, details, JSON, refresh, error, retry, empty"
            + (", Orders" if live else "")
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run(args.capture, args.live)
