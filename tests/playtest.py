import os
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch()
    for width,height in [(1280,800),(390,844),(320,700)]:
        page=browser.new_page(viewport={"width":width,"height":height})
        page.goto("http://127.0.0.1:8000")
        assert page.title().startswith("ATRIUM")
        page.get_by_text("Establish a settlement",exact=True).wait_for()
        page.locator("#recommendation").get_by_text("Construct a home",exact=True).wait_for()
        assert page.locator("#goals progress").count()==3
        page.get_by_role("button",name="Gather provisions").click()
        page.get_by_text("DAY 2",exact=True).wait_for()
        page.locator("#turn-result").get_by_text("Last order: Gather provisions",exact=True).wait_for()
        page.reload()
        page.get_by_text("DAY 2",exact=True).wait_for()
        assert page.locator("body").evaluate("(el) => el.scrollWidth <= window.innerWidth")
        os.makedirs("playtest-artifacts",exist_ok=True)
        page.screenshot(path=f"playtest-artifacts/frontier-{width}.png",full_page=True)
        page.close()
    browser.close()
