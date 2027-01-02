"""Run with Playwright and Chromium against an isolated fixture-provider server."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse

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
        # Observe actual hero transition starts from the slideshow's initialization.
        page.add_init_script("""
          window.heroTicks = [];
          new MutationObserver(records => {
            for (const record of records) {
              const el = record.target;
              if (!el.matches?.('.cinematic-hero')) continue;
              const index = el.dataset.slideIndex;
              if (index !== undefined && window.heroTicks.at(-1)?.[0] !== index) {
                window.heroTicks.push([index, performance.now()]);
              }
            }
          }).observe(document, {subtree: true, attributes: true, attributeFilter:['data-slide-index']});
        """)
        page.goto(BASE + "/")
        expect(page.locator(".cinematic-hero")).to_have_attribute(
            "data-slide-index", "2", timeout=18000
        )
        ticks = page.evaluate("window.heroTicks")
        first_delay = ticks[1][1] - ticks[0][1]
        next_delay = ticks[2][1] - ticks[1][1]
        assert 1750 <= first_delay <= 3200, ticks
        assert 2750 <= next_delay <= 4200, ticks
        print(f"Hero timing: first {first_delay:.0f}ms, following {next_delay:.0f}ms")
        expect(page.locator("header .brand")).to_contain_text("VOYAGEGRAPH")
        expect(page.locator("footer .brand")).to_contain_text("VOYAGEGRAPH")
        page.goto(BASE + "/routes")
        page.locator("#search-form [name=origin]").fill("Indore")
        page.locator("#search-form [name=destination]").fill("Bhopal")
        page.locator("#search-form button").click()
        expect(page.locator(".studio-road-route")).to_contain_text("123.4 km")
        expect(page.locator(".studio-road-route")).to_contain_text("2 h")
        expect(page.locator(".studio-road-alternatives")).to_contain_text("130.1 km")
        expect(page.locator(".studio-road-route")).to_contain_text(
            "An alternative travel data source was used."
        )
        for width in (390, 320):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), width
            expect(page.locator("header .brand")).to_be_visible()
        page.locator("#search-form [name=destination]").fill("Unavailable City")
        page.locator("#search-form button").click()
        expect(page.locator(".travel-option-empty")).to_contain_text(
            "A verified driving route is not available"
        )
        expect(page.locator("#results")).not_to_contain_text("HTTP 404")
        expect(page.locator(".studio-road-external a")).to_be_visible()
        assert page.locator(".studio-road-route").count() == 0
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto(BASE + "/plan?destination=Jaipur")
        expect(page.locator("#ai-draft")).to_be_enabled()
        expect(page.locator("#ai-draft")).not_to_be_checked()
        page.locator("#plan-form button[type=submit]").click()
        expect(page.locator(".trip-live-preview")).to_be_visible(timeout=5000)
        expect(page.locator(".studio-timeline")).to_be_visible(timeout=20000)
        expect(page.locator(".studio-compact-map .leaflet-container")).to_be_visible(timeout=20000)
        # Google Maps is available even when no in-app routing provider is configured.
        page.locator('[data-tab="4"]').click()
        expect(page.locator(".map-workspace")).to_be_visible()
        expect(page.locator(".map-google-button").first).to_be_visible()
        day_buttons = page.locator('.map-daybar [data-day]:not([data-day="-1"])')
        for i in range(day_buttons.count()):
            day_buttons.nth(i).click()
            if page.locator(".map-stop-entry").count():
                break
        expect(page.locator(".map-stop-entry .google-map-link").first).to_be_visible()
        page.locator('[data-map="base"]').select_option("stays-0")
        expect(page.locator(".map-start .google-map-link")).to_be_visible()
        for mode in ("walking", "driving", "transit"):
            page.locator(f'[data-mode="{mode}"]').click()
            external = page.locator(".map-google-button").first
            expect(external).to_be_visible()
            url = urlparse(external.get_attribute("href"))
            assert url.netloc == "www.google.com" and url.path == "/maps/dir/"
            query = parse_qs(url.query)
            assert query["api"] == ["1"] and query["travelmode"] == [mode]
            assert query["origin"] == ["26.9,75.8"]
            assert query["destination"]
            if mode == "transit":
                assert "waypoints" not in query
            expect(external).to_have_attribute("target", "_blank")
            expect(external).to_have_attribute("rel", "noopener noreferrer")
        for width in (390, 320):
            page.set_viewport_size({"width": width, "height": 850})
            expect(page.locator(".map-google-button").first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), width
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.locator('[data-day="-1"]').click()
        assert (
            urlparse(page.locator(".map-google-button").first.get_attribute("href")).path
            == "/maps/search/"
        )
        page.locator('[data-tab="0"]').click()
        expect(page.locator(".studio-timeline")).to_be_visible()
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
        page.locator('[name="username"]').fill("bad name")
        page.locator('[name="password"]').fill("short")
        page.locator('[name="confirm_password"]').fill("different")
        page.locator('[data-account-form] button[type="submit"]').click()
        for name in ("username", "password", "confirm_password"):
            expect(page.locator(f'[data-field-error="{name}"]')).to_be_visible()
        page.locator('[name="username"]').fill("  browser-test+voyage@Example.com  ")
        page.locator('[name="password"]').fill("browser-test-password-2027")
        page.locator('[name="confirm_password"]').fill("browser-test-password-2027")
        page.locator('[data-account="toggle-password"]').click()
        expect(page.locator('[name="password"]')).to_have_attribute("type", "text")
        page.locator('[data-account="toggle-password"]').click()
        expect(page.locator('[name="password"]')).to_have_attribute("type", "password")
        page.locator('[data-account-form] button[type="submit"]').click()
        expect(page.locator('[data-account="logout"]')).to_be_visible(timeout=15000)
        expect(page.locator(".studio-account-name")).to_contain_text(
            "browser-test+voyage@example.com"
        )
        page.locator('[data-open="0"]').click()
        page.locator("#sync-trip").click()
        expect(page.locator("[data-cloud-status]")).to_contain_text("Synced", timeout=15000)
        # Sign out, handle duplicate identifier and wrong-password errors, then
        # restore the synced trip from the server at mobile size.
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator('[data-account="logout"]').click()
        expect(page.locator("[data-account-form]")).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 900})
        page.locator('[data-account="register"]').click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        page.locator('[name="username"]').fill("browser-test+voyage@example.com")
        page.locator('[name="password"]').fill("browser-test-password-2027")
        page.locator('[name="confirm_password"]').fill("browser-test-password-2027")
        page.locator('[data-account-form] button[type="submit"]').click()
        expect(page.locator("[data-account-status]")).to_contain_text("Sign in instead")
        page.locator('[data-account="login"]').click()
        page.locator('[name="password"]').fill("wrong")
        page.locator('[data-account-form] button[type="submit"]').click()
        expect(page.locator("[data-account-status]")).to_contain_text("incorrect")
        page.locator('[name="password"]').fill("browser-test-password-2027")
        page.locator('[data-account-form] button[type="submit"]').click()
        expect(page.locator('[data-account="logout"]')).to_be_visible(timeout=15000)
        expect(page.locator(".studio-saved-card")).to_have_count(1)
        page.reload()
        expect(page.locator('[data-account="logout"]')).to_be_visible()
        expect(page.locator(".studio-saved-card")).to_have_count(1)
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.locator('[data-open="0"]').click()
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
