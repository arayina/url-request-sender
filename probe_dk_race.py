"""Reproduce the flaky scroll: run the runner's
exact flow (goto domcontentloaded, then scroll
immediately) several times and record whether
scrolling actually happened."""

from playwright.sync_api import sync_playwright

from core.browser_runner import BrowserRunner

URL = "https://www.digikala.com/product/dkp-22482179/"

runner = BrowserRunner("dk-race")

for attempt in range(5):
    with sync_playwright() as playwright:
        browser = runner.launch_browser(playwright)
        context = browser.new_context()
        page = context.new_page()

        page.goto(URL, timeout=60000, wait_until="domcontentloaded")

        # Same as the runner: scroll immediately,
        # page wait 4s, interval 1s.
        runner.scroll_during_page_wait(
            page,
            page_wait_seconds=4.0,
            scroll_amount=500,
            scroll_interval=1.0,
            stop_event=None,
        )

        y = page.evaluate("window.scrollY")
        h = page.evaluate("document.body.scrollHeight")
        print(f"attempt {attempt + 1}: scrollY={y} bodyHeight={h}")

        context.close()
        browser.close()
