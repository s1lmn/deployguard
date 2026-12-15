"""Offline and disposable: no application or host services required."""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    demo = Path(__file__).resolve().parents[1] / "public-demo"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("DG_CHROMIUM"))
        page = browser.new_page(offline=True, accept_downloads=True)
        page.set_default_timeout(5000)
        requests: list[str] = []
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto((demo / "index.html").as_uri())
        for width in (1366, 920, 768, 375, 320):
            page.set_viewport_size({"width": width, "height": 900})
            for language in ("ru", "en"):
                if page.locator("html").get_attribute("lang") != language:
                    page.locator("#lang").click()
                page.locator("#reset").click()
                expect(page.locator("#choose")).to_be_disabled()
                page.locator("#window-15").press("Space")
                expect(page.locator("#result")).to_contain_text("14:18")
                page.locator("#choose").click()
                with page.expect_download() as save:
                    page.locator("#download").click()
                plan = json.loads(save.value.path().read_bytes())
                assert plan["selected"] == "14:18" and not plan["restore_executed"]
                page.locator("#window-5").click()
                expect(page.locator("#choose")).to_be_disabled()
                expect(page.locator("#download")).to_be_hidden()
                page.locator("#status-ok").click()
                expect(page.locator("#result")).to_contain_text("14:28")
                page.locator("#status-future").click()
                expect(page.locator("#choose")).to_be_disabled()
                page.locator("#window-30").click()
                expect(page.locator("#result")).to_contain_text("14:18")
                expect(page.locator(".eligible")).to_have_count(2)
                for section in ("release", "failure", "restore"):
                    page.locator("#" + section).click()
                    expect(page.locator("#" + section)).to_have_attribute("aria-pressed", "true")
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                page.locator("#status-damaged").click()
                page.locator("#choose").click()
                page.locator("#reset").click()
                expect(page.locator("#download")).to_be_hidden()
                expect(page.locator("#window-5")).to_have_attribute("aria-pressed", "true")
        page.reload()
        expect(page.locator("#choose")).to_be_disabled()
        assert all(url.startswith(demo.as_uri() + "/") for url in requests), requests
        assert not errors, errors
        browser.close()
        print("Offline planner: RU/EN, selection, JSON, change, clock, evidence, reset, 320–1366 px")


if __name__ == "__main__":
    main()
