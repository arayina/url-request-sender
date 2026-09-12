"""Probe digikala directly: what can scroll,
what does our SCROLL_SCRIPT do on it."""

from playwright.sync_api import sync_playwright

from core.browser_runner import BrowserRunner, SCROLL_SCRIPT

URL = "https://www.digikala.com/product/dkp-22482179/"

runner = BrowserRunner("dk-probe")

with sync_playwright() as playwright:
    browser = runner.launch_browser(playwright)
    context = browser.new_context()
    page = context.new_page()

    page.goto(URL, timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(3000)

    info = page.evaluate("""() => {
        const se = document.scrollingElement;
        const body = document.body;
        const html = document.documentElement;

        // Count scrollable elements and keep top few
        const scrollables = [];
        for (const el of document.querySelectorAll('*')) {
            const style = window.getComputedStyle(el);
            const oy = style.overflowY;
            if (oy === 'auto' || oy === 'scroll') {
                const room = el.scrollHeight - el.clientHeight;
                if (room > 50) {
                    scrollables.push({
                        tag: el.tagName,
                        id: el.id,
                        cls: String(el.className).slice(0, 60),
                        room: room,
                    });
                }
            }
        }

        return {
            url: location.href,
            title: document.title,
            scrollY: window.scrollY,
            bodyOverflow: getComputedStyle(body).overflowY,
            htmlOverflow: getComputedStyle(html).overflowY,
            bodyH: body.scrollHeight,
            clientH: html.clientHeight,
            scrollables: scrollables.slice(0, 10),
            nScrollables: scrollables.length,
        };
    }""")

    for k, v in info.items():
        print(f"{k}: {v}")

    # Run our script a few times like the runner would
    results = []
    for i in range(4):
        r = page.evaluate(SCROLL_SCRIPT, 500)
        y = page.evaluate("window.scrollY")
        results.append((r, y))
        page.wait_for_timeout(500)

    print("\nSCROLL_SCRIPT runs (result, scrollY):")
    for r in results:
        print(f"  {r}")

    final_y = page.evaluate("window.scrollY")
    print(f"\nfinal scrollY = {final_y}")

    context.close()
    browser.close()
