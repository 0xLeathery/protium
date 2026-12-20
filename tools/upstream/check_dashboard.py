"""Exercise the generated preview in a fresh headless browser."""

import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

folder = Path(__file__).resolve().parents[2] / "build/upstream"
with sync_playwright() as engine:
    browser = engine.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1360, "height": 1020})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto((folder / "index.html").as_uri())
    snapshot = json.loads(
        (folder / page.get_by_text("Snapshot JSON").get_attribute("href")).read_text()
    )
    rows = snapshot["rows"]
    expect(page.locator(".row:visible")).to_have_count(len(rows))
    page.screenshot(path=str(folder / "desktop.png"))
    for card in page.locator("article").all():
        card.locator("summary").click()
        expect(card.locator("li").first).to_be_visible()
        card.locator("summary").click()
        href = card.locator(".draft").get_attribute("href")
        assert "## Acceptance checks" in (folder / href).read_text()
        assert card.locator('a[href^="https://"]').count()
    page.locator("#role").select_option("Mac build")
    expect(page.locator(".row:visible")).to_have_count(sum(r["active"] for r in rows))
    page.locator("#search").fill("FEX")
    expect(page.locator(".row:visible")).to_have_count(1)
    page.locator(".row:visible > summary").click()
    expect(page.locator(".row:visible .body")).to_be_visible()
    page.locator("#search").fill("missing-component")
    expect(page.locator("#results")).to_have_text("No matching pins")
    page.locator("#search").clear()
    page.locator("#status").select_option("Backport")
    expect(page.locator(".row:visible")).to_have_count(page.locator("article").count())
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=str(folder / "mobile.png"))
    assert not errors, errors
    print("Verified", len(rows), "rows and", page.locator("article").count(), "drafts")
    browser.close()
