"""Wider multi-site scroll probe: sites that
actually render content. Reports scroll
attempts, final position, and (when the
script found nothing) whether a real wheel
event moves anything."""

from playwright.sync_api import sync_playwright

from core.browser_runner import BrowserRunner, SCROLL_SCRIPT

URLS = [
    "https://www.amazon.com/",
    "https://www.cnn.com/",
    "https://www.nytimes.com/",
    "https://twitch.tv/",
    "https://x.com/",
    "https://www.google.com/search?q=playwright",
    "https://www.bbc.com/sport",
    "https://apnews.com/",
]

PAGE_WAIT = 12.0
INTERVAL = 1.0
AMOUNT = 500.0


class LoggingPage:
    def __init__(self, page):
        self._page = page
        self.attempts = []

    def __getattr__(self, name):
        return getattr(self._page, name)

    def evaluate(self, expression, arg=None):
        result = self._page.evaluate(expression, arg)

        if expression == SCROLL_SCRIPT:
            y = self._page.evaluate("window.scrollY")
            self.attempts.append((result, y))

        return result


runner = BrowserRunner("wide-probe")

with sync_playwright() as playwright:
    browser = runner.launch_browser(playwright)

    for url in URLS:
        context = browser.new_context()
        page = context.new_page()
        wrapped = LoggingPage(page)

        try:
            page.goto(url, timeout=45000, wait_until="domcontentloaded")
        except Exception as error:
            print(f"\n=== {url}\n    GOTO FAILED: {str(error)[:100]}")
            context.close()
            continue

        runner.scroll_during_page_wait(
            wrapped,
            page_wait_seconds=PAGE_WAIT,
            scroll_amount=AMOUNT,
            scroll_interval=INTERVAL,
            stop_event=None,
        )

        final_y = page.evaluate("window.scrollY")
        doc_h = page.evaluate("document.scrollingElement.scrollHeight")

        wheel_note = ""
        if not wrapped.attempts or all(
            r is None for r, _ in wrapped.attempts
        ):
            # Script never scrolled: does a real
            # wheel event move the page at all?
            page.mouse.move(640, 360)
            page.mouse.wheel(0, 800)
            page.wait_for_timeout(400)
            y_after_wheel = page.evaluate("window.scrollY")
            wheel_note = f" | wheel moved: {y_after_wheel - final_y}px"

        print(f"\n=== {url}")
        print(f"    attempts: {wrapped.attempts}")
        print(f"    final scrollY={final_y} docHeight={doc_h}{wheel_note}")

        context.close()

    browser.close()
