import os
import random
import subprocess
import sys
import threading
import time

from playwright.sync_api import (
    sync_playwright,
    Error as PlaywrightError,
)

from core.logger import Logger
from core.models import ProxyConfig
from core.statistics import RunStatistics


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
            "headless": True,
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

        random_page_wait: bool,
        random_request_wait: bool,

        proxy: ProxyConfig | None = None,
        stop_event: threading.Event | None = None,
    ):
        if not self.find_local_chromium_executable():
            self.install_browser()

        results = []
        self.results = results

        attempted_requests = 0
        successful_requests = 0
        failed_request = None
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

                    request_started_at = (
                        time.perf_counter()
                    )

                    request_failed = False

                    try:

                        response = page.goto(
                            url,
                            timeout=5000,
                            wait_until="load",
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

                            request_failed = True
                            failed_request = iteration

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

                        request_failed = True
                        failed_request = iteration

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

                        request_failed = True
                        failed_request = iteration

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

                        self.logger.error(
                            f"Request "
                            f"{iteration}/{total_requests} "
                            f"failed → {error} "
                            f"| duration="
                            f"{duration:.3f}s"
                        )

                    finally:

                        context.close()

                    # ---------------------------------
                    # Request failed
                    # ---------------------------------

                    if request_failed:

                        self.logger.error(
                            f"Instance failed at request "
                            f"{failed_request}/"
                            f"{total_requests}"
                        )

                        remaining_requests = (
                            total_requests
                            - attempted_requests
                        )

                        self.logger.error(
                            f"Execution stopped after "
                            f"{attempted_requests}/"
                            f"{total_requests} requests "
                            f"| successful="
                            f"{successful_requests} "
                            f"| failed=1 "
                            f"| remaining="
                            f"{remaining_requests}"
                        )

                        break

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

                    page_wait_seconds = (
                        random.uniform(
                            page_wait_min,
                            page_wait_max,
                        )
                        if random_page_wait
                        else page_wait_min
                    )

                    if page_wait_seconds > 0:

                        self.logger.info(
                            f"Page wait → "
                            f"{page_wait_seconds:.3f}s"
                        )

                        if stop_event:

                            stopped = stop_event.wait(
                                page_wait_seconds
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
                                page_wait_seconds
                            )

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

                elif failed_request is not None:

                    # Failure was already logged
                    # immediately after the failed request.
                    pass

                elif (
                    attempted_requests
                    == total_requests
                ):

                    self.logger.info(
                        f"Execution completed: "
                        f"{attempted_requests}/"
                        f"{total_requests} requests"
                    )

            finally:

                browser.close()

        return results

    def get_statistics(self):
        return RunStatistics.calculate(
            self.results
        )