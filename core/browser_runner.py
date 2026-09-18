import os
import random
import subprocess
import sys
import threading
import time
from typing import Callable

from playwright.sync_api import (
    sync_playwright,
    Error as PlaywrightError,
)

from core.logger import Logger
from core.ip_check import extract_ip
from core.models import ProxyConfig
from core.statistics import RunStatistics


# Scroll script: tries the window first;
# many sites (SPAs) disable body scrolling
# and scroll an inner container instead, so
# if the window cannot scroll, the largest
# scrollable element takes over.
#
# Window scrollability is decided
# geometrically (document taller than the
# viewport, not at its bottom) and the jump
# uses behavior 'instant': comparing scrollY
# before/after scrollBy breaks on pages with
# scroll-behavior: smooth, where the position
# changes asynchronously.
#
# The element scan pierces shadow DOM:
# component sites (YouTube and friends) keep
# their scroll containers inside shadow roots,
# invisible to a plain document query.
#
# Returns "window", "element", or null when
# the page has nothing scrollable (yet).
SCROLL_SCRIPT = """(dy) => {
    const scroller =
        document.scrollingElement
        || document.documentElement;

    if (
        scroller.scrollHeight
            > scroller.clientHeight + 1
        && scroller.scrollTop
            + scroller.clientHeight
            < scroller.scrollHeight - 1
    ) {
        const before = scroller.scrollTop;

        scroller.scrollTo({
            top: scroller.scrollTop + dy,
            behavior: 'instant',
        });

        if (scroller.scrollTop !== before) {
            return 'window';
        }
    }

    let target = null;
    let maxRoom = 0;

    const scan = (root) => {
        let nodes;

        try {
            nodes = root.querySelectorAll('*');
        } catch (error) {
            return;
        }

        for (const el of nodes) {
            try {
                const overflowY =
                    window.getComputedStyle(el).overflowY;

                if (
                    overflowY === 'auto'
                    || overflowY === 'scroll'
                ) {
                    const room =
                        el.scrollHeight
                        - el.clientHeight
                        - el.scrollTop;

                    if (room > maxRoom) {
                        maxRoom = room;
                        target = el;
                    }
                }
            } catch (error) {
                // Elements can be in a half-built
                // state while the page loads; a
                // style query on them can throw.
            }

            if (el.shadowRoot) {
                scan(el.shadowRoot);
            }
        }
    };

    scan(document);

    if (target) {
        target.scrollTo({
            top: target.scrollTop + dy,
            behavior: 'instant',
        });
        return 'element';
    }

    return null;
}"""

# While a page has nothing scrollable yet it
# is almost certainly still rendering (the
# request only waits for domcontentloaded),
# so re-check far more often than the normal
# human-paced scroll interval to catch the
# moment content appears.
SCROLL_RETRY_SECONDS = 0.25

# This page returns only the public address seen by
# the caller.  It is opened in the same browser and
# with the same launch-level proxy as target pages,
# so the value is the actual egress IP for a run.
PUBLIC_IP_CHECK_URL = "https://api.ipify.org"


class BrowserRunner:

    def __init__(self, instance_name: str):
        self.instance_name = instance_name
        self.logger = Logger(instance_name)

        self.results = []

    def find_local_chromium_executable(
        self,
        prefer_headless: bool = False,
    ) -> str | None:
        """Locate a local Chromium build. In
        headed mode the full Chrome must win:
        chrome-headless-shell has no UI, so a
        "show browser" run launched with it
        would open nothing."""

        chrome_locations = []
        headless_locations = []

        local_app_data = os.environ.get(
            "LOCALAPPDATA",
            "",
        )

        if local_app_data:
            ms_pw_dir = os.path.join(
                local_app_data,
                "ms-playwright",
            )

            if os.path.exists(ms_pw_dir):
                for folder in os.listdir(ms_pw_dir):

                    headless_path = os.path.join(
                        ms_pw_dir,
                        folder,
                        "chrome-headless-shell-win64",
                        "chrome-headless-shell.exe",
                    )

                    if os.path.exists(headless_path):
                        headless_locations.append(
                            headless_path
                        )

                    chrome_path = os.path.join(
                        ms_pw_dir,
                        folder,
                        "chrome-win64",
                        "chrome.exe",
                    )

                    if os.path.exists(chrome_path):
                        chrome_locations.append(
                            chrome_path
                        )

        project_chrome = os.path.join(
            os.getcwd(),
            "chrome-win64",
            "chrome.exe",
        )

        if os.path.exists(project_chrome):
            chrome_locations.append(
                project_chrome
            )

        ordered = (
            headless_locations + chrome_locations
            if prefer_headless
            else chrome_locations + headless_locations
        )

        return ordered[0] if ordered else None

    def install_browser(self):
        cmd = [
            sys.executable,
            "-m",
            "playwright",
            "install",
            "chromium",
        ]

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        if process.stdout:
            for line in iter(
                process.stdout.readline,
                "",
            ):
                stripped = line.strip()

                if stripped:
                    print(
                        f"[Installer] {stripped}"
                    )

            process.stdout.close()

        process.wait()

        if process.returncode != 0:
            raise RuntimeError(
                "Chromium installation failed: "
                f"{process.returncode}"
            )

    def launch_browser(
        self,
        playwright,
        proxy: ProxyConfig | None = None,
        headless: bool = False,
    ):
        exec_path = (
            self.find_local_chromium_executable(
                prefer_headless=headless,
            )
        )

        launch_options = {
            "headless": headless,
        }

        if proxy is not None:

            launch_options["proxy"] = {
                "server": (
                    f"{proxy.type}://"
                    f"{proxy.host}:"
                    f"{proxy.port}"
                )
            }

            if proxy.username:
                launch_options["proxy"]["username"] = (
                    proxy.username
                )

            if proxy.password:
                launch_options["proxy"]["password"] = (
                    proxy.password
                )

        if exec_path:
            return playwright.chromium.launch(
                executable_path=exec_path,
                **launch_options,
            )

        try:
            return playwright.chromium.launch(
                channel="chromium",
                **launch_options,
            )

        except Exception:
            return playwright.chromium.launch(
                **launch_options,
            )

    def run(
        self,
        instance_name: str,
        url: str,
        total_requests: int,

        page_wait_min: float,
        page_wait_max: float,

        request_wait_min: float,
        request_wait_max: float,

        page_timeout_seconds: float,

        random_page_wait: bool,
        random_request_wait: bool,

        scroll_enabled: bool = False,
        scroll_amount: float = 500.0,
        scroll_interval: float = 1.0,

        show_browser: bool = True,

        proxy: ProxyConfig | None = None,
        stop_event: threading.Event | None = None,

        resume_results: list | None = None,
        on_result: Callable | None = None,
    ):
        if not self.find_local_chromium_executable():
            self.install_browser()

        results = list(resume_results or [])
        self.results = results

        attempted_requests = 0
        successful_requests = 0
        failed_requests = 0
        stopped = False

        with sync_playwright() as playwright:

            browser = self.launch_browser(
                playwright,
                proxy=proxy,
                headless=not show_browser,
            )

            try:
                public_ip_logged = False

                # ---------------------------------
                # Requests
                # ---------------------------------

                for iteration in range(
                    1,
                    total_requests + 1,
                ):

                    # ---------------------------------
                    # Check stop before request
                    # ---------------------------------

                    if (
                        stop_event
                        and stop_event.is_set()
                    ):
                        stopped = True

                        self.logger.warning(
                            f"Execution stopped before "
                            f"request {iteration}/"
                            f"{total_requests}"
                        )

                        break

                    context = browser.new_context()
                    page = context.new_page()

                    if not public_ip_logged:
                        self._log_public_ip(
                            page,
                            page_timeout_seconds,
                            proxy,
                        )
                        public_ip_logged = True

                    self.logger.info(
                        f"Request "
                        f"{iteration}/{total_requests} "
                        f"started → {url}"
                    )

                    # Page wait duration for this
                    # iteration, computed up front:
                    # the page stays open for the
                    # whole wait, scrolling or not.
                    page_wait_seconds = (
                        random.uniform(
                            page_wait_min,
                            page_wait_max,
                        )
                        if random_page_wait
                        else page_wait_min
                    )

                    scroll_during_wait = (
                        scroll_enabled
                        and page_wait_seconds > 0
                    )

                    request_started_at = (
                        time.perf_counter()
                    )

                    try:

                        response = page.goto(
                            url,
                            timeout=int(page_timeout_seconds * 1000),
                            wait_until="domcontentloaded",
                        )

                        duration = (
                            time.perf_counter()
                            - request_started_at
                        )

                        if response is None:

                            result = {
                                "success": False,
                                "status": None,
                                "url": page.url,
                                "title": page.title(),
                                "duration": round(
                                    duration,
                                    3,
                                ),
                            }

                        else:

                            status_code = response.status

                            result = {
                                "success": (
                                    status_code < 400
                                ),
                                "status": status_code,
                                "status_text": (
                                    response.status_text
                                    or "OK"
                                ),
                                "url": page.url,
                                "title": page.title(),
                                "duration": round(
                                    duration,
                                    3,
                                ),
                            }

                        results.append(result)
                        attempted_requests += 1

                        if on_result:
                            on_result()

                        # ---------------------------------
                        # Request result
                        # ---------------------------------

                        if result.get("success"):

                            successful_requests += 1

                            self.logger.info(
                                f"Request "
                                f"{iteration}/{total_requests} "
                                f"completed → "
                                f"status="
                                f"{result.get('status')} "
                                f"| duration="
                                f"{result['duration']}s"
                            )

                        else:

                            failed_requests += 1

                            self.logger.error(
                                f"Request "
                                f"{iteration}/{total_requests} "
                                f"failed → "
                                f"status="
                                f"{result.get('status')} "
                                f"| duration="
                                f"{result['duration']}s"
                            )

                    except PlaywrightError as error:

                        duration = (
                            time.perf_counter()
                            - request_started_at
                        )

                        failed_requests += 1

                        result = {
                            "success": False,
                            "error": str(error),
                            "duration": round(
                                duration,
                                3,
                            ),
                        }

                        results.append(result)
                        attempted_requests += 1

                        if on_result:
                            on_result()

                        self.logger.error(
                            f"Request "
                            f"{iteration}/{total_requests} "
                            f"failed → {error} "
                            f"| duration="
                            f"{duration:.3f}s"
                        )

                    except Exception as error:

                        duration = (
                            time.perf_counter()
                            - request_started_at
                        )

                        failed_requests += 1

                        result = {
                            "success": False,
                            "error": str(error),
                            "duration": round(
                                duration,
                                3,
                            ),
                        }

                        results.append(result)
                        attempted_requests += 1

                        if on_result:
                            on_result()

                        self.logger.error(
                            f"Request "
                            f"{iteration}/{total_requests} "
                            f"failed → {error} "
                            f"| duration="
                            f"{duration:.3f}s"
                        )

                    finally:

                        if iteration == total_requests:
                            # Last request: no page
                            # wait follows, so close
                            # the page now. Otherwise
                            # it stays open through
                            # the page wait below.
                            context.close()

                    # ---------------------------------
                    # All requests completed
                    # ---------------------------------

                    if iteration == total_requests:

                        self.logger.info(
                            f"All {total_requests} "
                            f"requests completed successfully"
                        )

                        break

                    # ---------------------------------
                    # Page wait
                    # ---------------------------------

                    if page_wait_seconds > 0:

                        self.logger.info(
                            f"Page wait → "
                            f"{page_wait_seconds:.3f}s"
                        )

                        if scroll_during_wait:

                            stopped = self.scroll_during_page_wait(
                                page,
                                page_wait_seconds,
                                scroll_amount,
                                scroll_interval,
                                stop_event,
                            )

                        elif stop_event:

                            stopped = stop_event.wait(
                                page_wait_seconds
                            )

                        else:

                            time.sleep(
                                page_wait_seconds
                            )

                            stopped = False

                        # The page stayed open for
                        # the whole wait; close it
                        # before the request wait.
                        context.close()

                        if stopped:

                            self.logger.warning(
                                f"Execution stopped "
                                f"after request "
                                f"{iteration}/"
                                f"{total_requests}"
                            )

                            break

                    else:

                        # No page wait configured:
                        # close the page right away.
                        context.close()

                    # ---------------------------------
                    # Request wait
                    # ---------------------------------

                    if (
                        iteration < total_requests
                    ):

                        request_wait_seconds = (
                            random.uniform(
                                request_wait_min,
                                request_wait_max,
                            )
                            if random_request_wait
                            else request_wait_min
                        )

                        if request_wait_seconds > 0:

                            self.logger.info(
                                f"Request wait → "
                                f"{request_wait_seconds:.3f}s"
                            )

                            if stop_event:

                                stopped = stop_event.wait(
                                    request_wait_seconds
                                )

                                if stopped:

                                    self.logger.warning(
                                        f"Execution stopped "
                                        f"after request "
                                        f"{iteration}/"
                                        f"{total_requests}"
                                    )

                                    break

                            else:

                                time.sleep(
                                    request_wait_seconds
                                )

                # ---------------------------------
                # Final execution status
                # ---------------------------------

                if stopped:

                    remaining_requests = (
                        total_requests
                        - attempted_requests
                    )

                    self.logger.warning(
                        f"Execution stopped at "
                        f"{attempted_requests}/"
                        f"{total_requests} requests "
                        f"| remaining="
                        f"{remaining_requests}"
                    )

                elif (
                    attempted_requests
                    == total_requests
                ):

                    self.logger.info(
                        f"Execution completed: "
                        f"{attempted_requests}/{total_requests} requests "
                        f"| successful={successful_requests} "
                        f"| failed={failed_requests}"
                    )

            finally:

                browser.close()

        return results

    def _log_public_ip(
        self,
        page,
        page_timeout_seconds: float,
        proxy: ProxyConfig | None,
    ):
        """Log the egress address used by this browser run.

        The check uses the same browser page that will load the
        first target, so its proxy route is identical without
        creating another browser context. Failures are non-fatal:
        an unreachable IP service must not prevent target requests
        from running.
        """

        try:
            response = page.goto(
                PUBLIC_IP_CHECK_URL,
                timeout=int(page_timeout_seconds * 1000),
                wait_until="domcontentloaded",
            )

            if response is None or response.status >= 400:
                status = response.status if response else "no response"
                raise RuntimeError(
                    f"IP service returned {status}"
                )

            public_ip = extract_ip(page.content())

            if not public_ip:
                raise RuntimeError(
                    "IP service did not return an IP address"
                )

            route = "direct connection"

            if proxy:
                route = (
                    f"proxy={proxy.type}://"
                    f"{proxy.host}:{proxy.port}"
                )

            self.logger.info(
                f"Public egress IP → {public_ip} | {route}"
            )

        except Exception as error:
            self.logger.warning(
                "Could not determine public egress IP "
                f"→ {error} | continuing requests"
            )

    def scroll_during_page_wait(
        self,
        page,
        page_wait_seconds: float,
        scroll_amount: float,
        scroll_interval: float,
        stop_event: threading.Event | None = None,
    ) -> bool:
        """Scroll gradually inside the existing
        page wait window. The total elapsed time
        stays bounded by page_wait_seconds: the
        deadline is fixed up front and each wait
        is capped to the time left.

        Direct scrollTop control is primary (it
        is verifiable and works even where input
        events cannot, e.g. chrome-headless-shell);
        a real wheel event at the viewport center
        is the fallback for scrollers the script
        cannot see — iframes and closed shadow
        trees — because a wheel scrolls whatever
        sits under the cursor.

        Returns True when the stop event was set
        during the wait, False otherwise. Scroll
        errors are logged and never propagate:
        the page wait itself always completes.
        """

        deadline = (
            time.monotonic()
            + page_wait_seconds
        )

        # The request only waits for
        # domcontentloaded, so SPA content often
        # renders after the first scroll attempt
        # and the page reports nothing scrollable
        # yet. That is not permanent: re-check
        # quickly and log the deferral only once.
        warned_no_scroll = False
        last_wheel_at = 0.0

        while True:

            if (
                stop_event
                and stop_event.is_set()
            ):
                return True

            remaining = (
                deadline - time.monotonic()
            )

            if remaining <= 0:
                return False

            try:
                scroll_target = page.evaluate(
                    SCROLL_SCRIPT,
                    scroll_amount,
                )

            except Exception as error:
                # A page that cannot be scrolled
                # (or is already closing) must not
                # fail the request: log once, then
                # wait out the remaining page wait
                # without scrolling.
                self.logger.warning(
                    f"Scrolling failed → "
                    f"{error} | continuing "
                    f"page wait without scrolling"
                )

                return self._wait_remaining(
                    deadline,
                    stop_event,
                )

            if scroll_target is None:
                # Nothing scrollable yet: the page
                # may still be rendering. Re-check
                # soon rather than giving up, and
                # fall back to a real wheel event —
                # paced like a normal scroll, not
                # like the fast re-check — for
                # scrollers the script cannot see.
                if not warned_no_scroll:
                    self.logger.info(
                        "Scrolling deferred → "
                        "no scrollable content yet | "
                        "retrying during page wait"
                    )
                    warned_no_scroll = True

                if (
                    time.monotonic() - last_wheel_at
                    >= scroll_interval
                ):
                    self._wheel_fallback(
                        page,
                        scroll_amount,
                    )

                    last_wheel_at = time.monotonic()

                pause = min(
                    scroll_interval,
                    SCROLL_RETRY_SECONDS,
                    deadline - time.monotonic(),
                )

            else:
                # Interruptible pause between real
                # scrolls, never longer than the
                # time left in the page wait.
                pause = min(
                    scroll_interval,
                    deadline - time.monotonic(),
                )

            if pause > 0:

                if stop_event:

                    if stop_event.wait(pause):
                        return True

                else:
                    time.sleep(pause)

    def _wheel_fallback(
        self,
        page,
        scroll_amount: float,
    ):
        """Send a real wheel event at the
        viewport center. Best effort: failures
        (or a wheel that scrolls nothing) are
        silently ignored — the next script
        attempt follows right after."""

        try:
            viewport = (
                page.viewport_size
                or {}
            )

            page.mouse.move(
                viewport.get("width", 400) / 2,
                viewport.get("height", 300) / 2,
            )

            page.mouse.wheel(0, scroll_amount)

        except Exception:
            # Headless shells without a real
            # input pipeline, or a page already
            # closing: nothing to do.
            pass

    def _wait_remaining(
        self,
        deadline: float,
        stop_event: threading.Event | None,
    ) -> bool:
        """Wait out whatever is left of the
        page wait after scrolling stops, still
        interruptible by the stop event."""

        remaining = (
            deadline - time.monotonic()
        )

        if remaining <= 0:
            return False

        if stop_event:
            return stop_event.wait(remaining)

        time.sleep(remaining)

        return False

    def get_statistics(self):
        return RunStatistics.calculate(
            self.results
        )
