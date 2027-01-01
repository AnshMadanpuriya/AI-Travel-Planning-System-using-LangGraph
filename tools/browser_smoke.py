"""Run with Playwright and Chromium against an isolated fixture-provider server."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

BASE = os.getenv("VOYAGEGRAPH_SMOKE_URL", "http://127.0.0.1:8765")


def run():
    with sync_playwright() as p, TemporaryDirectory() as tmp:
        browser = p.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH") or None, args=["--no-sandbox"]
        )
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE + "/plan?destination=Jaipur")
        page.locator("#plan-form button[type=submit]").click()
        expect(page.locator(".studio-timeline")).to_be_visible(timeout=20000)
        expect(page.locator(".studio-compact-map .leaflet-container")).to_be_visible(timeout=20000)
        activities = page.locator(".studio-activity")
        first = activities.first.locator("h4").inner_text()
        activities.first.locator('[data-act="down"]').click()
        expect(activities.nth(1).locator("h4")).to_have_text(first)
        activities.first.locator('[data-act="edit"]').click()
        page.locator('[data-activity-form] [name="title"]').fill("Edited activity")
        page.locator('[data-activity-form] button[type="submit"]').click()
        expect(activities.first.locator("h4")).to_have_text("Edited activity")
        activities.first.locator('[data-act="replace"]').click()
        page.locator('[data-activity-form] [name="place"]').select_option("0")
        page.locator('[data-activity-form] button[type="submit"]').click()
        expect(activities.first.locator("h4")).to_have_text("Museum")
        activities.first.locator('[data-act="remove"]').click()
        expect(page.locator('[data-editor="undo"]')).to_be_enabled()
        page.locator('[data-editor="undo"]').click()
        expect(activities.first.locator("h4")).to_have_text("Museum")
        page.locator('[data-editor="add"]').first.click()
        page.locator('[data-activity-form] [name="title"]').fill("Extra visit")
        page.locator('[data-activity-form] button[type="submit"]').click()
        expect(activities.last.locator("h4")).to_have_text("Extra visit")
        # Native drag-and-drop across days, then undo back to the selected first day.
        page.set_viewport_size({"width": 1440, "height": 1600})
        page.locator(".studio-editor").scroll_into_view_if_needed()
        dragged = activities.last.locator("h4").inner_text()
        activities.last.locator(".studio-grip").drag_to(page.locator('[data-editor-day="2"]'))
        expect(page.locator('[data-editor-day="2"]')).to_have_attribute("aria-pressed", "true")
        expect(page.locator(".studio-activity").last.locator("h4")).to_have_text(dragged)
        page.locator('[data-editor="undo"]').click()
        page.locator('[data-editor-day="1"]').click()
        page.locator('[data-tab="3"]').click()
        page.locator('[data-expense-form] [name="amount"]').fill("500")
        page.locator('[data-expense-form] [name="description"]').fill("Lunch")
        page.locator('[data-expense-form] button[type="submit"]').click()
        expect(page.locator(".budget-daily-row")).to_be_visible()
        expect(page.locator(".budget-expense-row")).to_contain_text("Lunch")
        page.locator('[data-tab="2"]').click()
        expect(page.locator(".weather-current")).to_contain_text("Jaipur")
        page.locator("#save-trip").click()
        with page.expect_download(timeout=20000) as download:
            page.locator("#download-pdf").click()
        file = Path(tmp) / "trip.pdf"
        download.value.save_as(file)
        assert file.read_bytes().startswith(b"%PDF")
        page.goto(BASE + "/trips")
        expect(page.locator(".studio-saved-card")).to_have_count(1)
        page.locator('[data-account="register"]').click()
        page.locator('[name="username"]').fill("browser-test")
        page.locator('[name="password"]').fill("browser-test-password-2027")
        page.locator('[data-account-form] button[type="submit"]').click()
        expect(page.locator('[data-account="logout"]')).to_be_visible(timeout=15000)
        page.locator('[data-open="0"]').click()
        page.locator("#sync-trip").click()
        expect(page.locator("[data-cloud-status]")).to_contain_text("Synced", timeout=15000)
        page.locator("#share-trip").click()
        page.locator('[data-share="view"]').click()
        link = page.locator("[data-share-link]")
        expect(link).to_be_visible()
        shared = browser.new_page()
        shared.goto(link.input_value())
        expect(shared.locator(".studio-shared-days")).to_be_visible(timeout=15000)
        assert "Lunch" not in shared.locator("#share-preview").inner_text()
        shared.close()
        page.locator('[data-share="close"]').click()
        page.goto(BASE + "/trips")
        page.locator('[data-copy="0"]').click()
        expect(page.locator(".studio-saved-card")).to_have_count(2)
        page.locator('[data-compare="0"]').check()
        page.locator('[data-compare="1"]').check()
        page.locator("#compare-trips").click()
        expect(page.locator(".studio-compare table")).to_be_visible()
        for width in (1440, 768, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.locator('[data-open="0"]').click()
            expect(page.locator(".studio-timeline")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), width
        page.locator('[data-editor="map"]').click()
        expect(page.locator(".studio-compact-map .leaflet-container")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        page.locator('[data-tab="3"]').click()
        expect(page.locator(".budget-daily-row")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        page.evaluate("navigator.serviceWorker.ready")
        ctx.set_offline(True)
        page.goto(BASE + "/trips")
        expect(page.locator(".studio-saved-card")).to_have_count(2, timeout=15000)
        page.locator('[data-open="0"]').click()
        expect(page.locator(".studio-timeline")).to_be_visible()
        with page.expect_download(timeout=15000) as offline_pdf:
            page.locator("#download-pdf").click()
        offline_pdf.value.save_as(Path(tmp) / "offline.pdf")
        assert not errors, errors
        print(
            "PASS: desktop/tablet/mobile editing, mapped timeline, expense chart, weather UI, PDF, account sync, share, compare, offline reload + PDF."
        )
        browser.close()


if __name__ == "__main__":
    run()
