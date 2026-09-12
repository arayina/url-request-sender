"""Multi-site scroll probe: run the runner's
exact flow (goto domcontentloaded, then
scroll_during_page_wait) on several real sites
and log what each scroll attempt returned."""

from playwright.sync_api import sync_playwright

from core.browser_runner import BrowserRunner, SCROLL_SCRIPT

URLS = [
    "https://en.wikipedia.org/wiki/Chromium_(web_browser)",
    "https://www.bbc.com/news",
    "https://github.com/microsoft/playwright",
    "https://stackoverflow.com/questions",
    "https://news.ycombinator.com",
    "https://www.youtube.com",
    "https://www.reddit.com",
    "https://www.digikala.com/product/dkp-22482179/",
]

PAGE_WAIT = 8.0
INTERVAL = 1.0
AMOUNT = 500.0


class LoggingPage:
    """Delegates to the real page but records
    what every SCROLL_SCRIPT evaluate returned,
    plus the window position right after."""

    def __init__(self, page):
        self._page = page
        self.attempts = []

    def __getattr__(self, name):
        return getattr(self._page, name)

    def evaluate(self, expression, arg=None):
        result = self._page.evaluate(expression, arg)

        if expression is SCROLL_SCRIPT or expression == SCROLL_SCRIPT:
            y = self._page.evaluate("window.scrollY")
            self.attempts.append((result, y))

        return result


runner = BrowserRunner("multi-probe")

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
        doc_h = page.evaluate(
            "document.scrollingElement.scrollHeight"
        )

        print(f"\n=== {url}")
        print(f"    attempts: {wrapped.attempts}")
        print(f"    final scrollY={final_y} docHeight={doc_h}")

        context.close()

    browser.close()
