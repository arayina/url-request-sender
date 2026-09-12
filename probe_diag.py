"""Diagnose failing sites: which element is the
real scroller, what overflow does it have, and
can scrollTop actually be assigned to it?"""

from playwright.sync_api import sync_playwright

from core.browser_runner import BrowserRunner

URLS = [
    "https://stackoverflow.com/questions",
    "https://www.reddit.com",
    "https://www.youtube.com",
]

DIAG_SCRIPT = """() => {
    const out = {
        htmlOverflow: '?',
        bodyOverflow: '?',
        htmlScrollH: document.documentElement.scrollHeight,
        htmlClientH: document.documentElement.clientHeight,
        bodyScrollH: document.body ? document.body.scrollHeight : 0,
        windowMoved: false,
        scrollingElement: document.scrollingElement
            ? document.scrollingElement.tagName
            : null,
        readyState: document.readyState,
        candidates: [],
    };

    try {
        out.htmlOverflow = getComputedStyle(document.documentElement).overflow;
        out.bodyOverflow = getComputedStyle(document.body).overflow;
    } catch (e) {}

    try {
        const yBefore = window.scrollY;
        window.scrollTo(0, yBefore + 300);
        out.windowMoved = window.scrollY !== yBefore;
        window.scrollTo(0, yBefore);
    } catch (e) {}

    for (const el of document.querySelectorAll('*')) {
        try {
            if (!(el instanceof Element)) continue;
            const room = el.scrollHeight - el.clientHeight;
            if (room <= 100 || el.clientHeight <= 50) continue;

            let overflowY = '?';
            try { overflowY = getComputedStyle(el).overflowY; } catch (e) {}

            // Can scrollTop actually be assigned,
            // whatever the overflow says?
            const before = el.scrollTop;
            el.scrollTop = before + 50;
            const moved = el.scrollTop !== before;
            el.scrollTop = before;

            const rect = el.getBoundingClientRect();

            out.candidates.push({
                tag: el.tagName,
                id: el.id,
                cls: String(el.className).slice(0, 40),
                room: room,
                overflowY: overflowY,
                programmable: moved,
                visible: rect.width > 100 && rect.height > 100,
                inViewport: rect.top < innerHeight && rect.bottom > 0,
            });
        } catch (e) {}
    }

    out.candidates.sort((a, b) => b.room - a.room);
    out.candidates = out.candidates.slice(0, 10);
    return out;
}"""

runner = BrowserRunner("diag-probe")

with sync_playwright() as playwright:
    browser = runner.launch_browser(playwright)

    for url in URLS:
        context = browser.new_context()
        page = context.new_page()

        try:
            page.goto(url, timeout=45000, wait_until="domcontentloaded")
        except Exception as error:
            print(f"\n=== {url}\n    GOTO FAILED: {str(error)[:100]}")
            context.close()
            continue

        page.wait_for_timeout(8000)

        try:
            info = page.evaluate(DIAG_SCRIPT)
        except Exception as error:
            print(f"\n=== {url}\n    EVAL FAILED: {str(error)[:200]}")
            context.close()
            continue

        print(f"\n=== {url}")
        for k in (
            "htmlOverflow",
            "bodyOverflow",
            "htmlScrollH",
            "htmlClientH",
            "bodyScrollH",
            "windowMoved",
            "scrollingElement",
            "readyState",
        ):
            print(f"    {k}: {info[k]}")

        for c in info["candidates"]:
            print(f"      {c}")

        context.close()

    browser.close()
