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
from core.models import ProxyConfig
from core.statistics import RunStatistics


# Scroll script: tries the window first;
# many sites (SPAs) disable body scrolling
# and scroll an inner container instead, so
# if the window did not move, the largest
# scrollable element takes over.
#
# Returns "window", "element", or null when
# the page has nothing scrollable.
SCROLL_SCRIPT = """(dy) => {
    const before = window.scrollY;
    window.scrollBy(0, dy);
    if (window.scrollY !== before) {
        return 'window';
    }

    let target = null;
    let maxRoom = 0;

    for (const el of document.querySelectorAll('*')) {
        const style = window.getComputedStyle(el);
        const overflowY = style.overflowY;

        if (overflowY !== 'auto' && overflowY !== 'scroll') {
            continue;
        }

        const room = el.scrollHeight - el.clientHeight - el.scrollTop;

        if (room > maxRoom) {
            maxRoom = room;
            target = el;
        }
    }

    if (target) {
        target.scrollTop += dy;
        return 'element';
    }

    return null;
}"""


class BrowserRunner:

    def __init__(self, instance_name: str):
        self.instance_name = instance_name
        self.logger = Logger(instance_name)

        self.results = []

    def find_local_chromium_executable(self) -> str | None:
        search_locations = []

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
                        search_locations.append(
                            headless_path
                        )

                    chrome_path = os.path.join(
                        ms_pw_dir,
                        folder,
                        "chrome-win64",
                        "chrome.exe",
                    )

                    if os.path.exists(chrome_path):
                        search_locations.append(
                            chrome_path
                        )

        project_chrome = os.path.join(
            os.getcwd(),
            "chrome-win64",
            "chrome.exe",
        )

        if os.path.exists(project_chrome):
            search_locations.append(
                project_chrome
            )

        return (
            search_locations[0]
            if search_locations
            else None
        )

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
    ):
        exec_path = (
            self.find_local_chromium_executable()
        )

        launch_options = {
            "headless": False,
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
            )

            try:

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

                    self.logger.info(
                        f"Request "
                        f"{iteration}/{total_requests} "
                        f"started → {url}"
                    )

                    context = browser.new_context()
                    page = context.new_page()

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

        Returns True when the stop event was set
        during the wait, False otherwise. Scroll
        errors are logged and never propagate:
        the page wait itself always completes.
        """

        deadline = (
            time.monotonic()
            + page_wait_seconds
        )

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

            # window.scrollBy instead of
            # mouse.wheel: wheel events do
            # not actually scroll in
            # chrome-headless-shell (no
            # real input pipeline), while
            # scrollBy works everywhere.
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
                # Nothing on the page can scroll
                # (yet): stop trying and wait out
                # the page wait quietly.
                self.logger.warning(
                    "Scrolling skipped → "
                    "no scrollable content on page | "
                    "continuing page wait"
                )

                return self._wait_remaining(
                    deadline,
                    stop_event,
                )

            # Interruptible pause between scrolls,
            # never longer than the time left in
            # the page wait window.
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
