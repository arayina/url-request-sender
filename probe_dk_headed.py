"""Headed-mode probe on digikala: launch the
real visible Chrome, scroll like the runner
does, screenshot before/after."""

from playwright.sync_api import sync_playwright

from core.browser_runner import BrowserRunner

URL = "https://www.digikala.com/product/dkp-22482179/"

runner = BrowserRunner("dk-headed")

with sync_playwright() as playwright:
    # Force headed via the project's own
    # local-Chrome lookup, like a user-run
    # with headless=False.
    exec_path = (
        runner.find_local_chromium_executable()
    )

    print(f"executable: {exec_path}")

    browser = (
        playwright.chromium.launch(
            executable_path=exec_path,
            headless=False,
        )
    )

    context = browser.new_context(
        no_viewport=True,
    )
    page = context.new_page()

    page.goto(URL, timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(3000)

    page.screenshot(path="dk_before.png")

    stopped = runner.scroll_during_page_wait(
        page,
        page_wait_seconds=4.0,
        scroll_amount=500,
        scroll_interval=1.0,
        stop_event=None,
    )

    y = page.evaluate("window.scrollY")
    page.screenshot(path="dk_after.png")

    print(f"stopped={stopped} final scrollY={y}")

    context.close()
    browser.close()
