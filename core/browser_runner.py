import os
import random
import subprocess
import sys
import threading
import time

from playwright.sync_api import sync_playwright, Error as PlaywrightError

from core.models import ProxyConfig


class BrowserRunner:

    def find_local_chromium_executable(self) -> str | None:
        search_locations = []

        local_app_data = os.environ.get("LOCALAPPDATA", "")

        if local_app_data:
            ms_pw_dir = os.path.join(
                local_app_data,
                "ms-playwright"
            )

            if os.path.exists(ms_pw_dir):
                for folder in os.listdir(ms_pw_dir):

                    headless_path = os.path.join(
                        ms_pw_dir,
                        folder,
                        "chrome-headless-shell-win64",
                        "chrome-headless-shell.exe"
                    )

                    if os.path.exists(headless_path):
                        search_locations.append(headless_path)

                    chrome_path = os.path.join(
                        ms_pw_dir,
                        folder,
                        "chrome-win64",
                        "chrome.exe"
                    )

                    if os.path.exists(chrome_path):
                        search_locations.append(chrome_path)

        project_chrome = os.path.join(
            os.getcwd(),
            "chrome-win64",
            "chrome.exe"
        )

        if os.path.exists(project_chrome):
            search_locations.append(project_chrome)

        return search_locations[0] if search_locations else None

    def install_browser(self):
        cmd = [
            sys.executable,
            "-m",
            "playwright",
            "install",
            "chromium"
        ]

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        if process.stdout:
            for line in iter(process.stdout.readline, ""):
                stripped = line.strip()

                if stripped:
                    print(f"[Installer] {stripped}")

            process.stdout.close()

        process.wait()

        if process.returncode != 0:
            raise RuntimeError(
                f"Chromium installation failed: "
                f"{process.returncode}"
            )

    def launch_browser(
        self,
        playwright,
        proxy: ProxyConfig | None = None,
    ):
        exec_path = self.find_local_chromium_executable()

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
                **launch_options
            )

        try:
            return playwright.chromium.launch(
                channel="chromium",
                **launch_options
            )

        except Exception:
            return playwright.chromium.launch(
                **launch_options
            )

    def run(
        self,
        url: str,
        total_requests: int,
        min_sec: float,
        max_sec: float,
        random_wait: bool,
        proxy: ProxyConfig | None = None,
        stop_event: threading.Event | None = None,
    ):
        if not self.find_local_chromium_executable():
            self.install_browser()

        results = []

        with sync_playwright() as playwright:

            browser = self.launch_browser(
                playwright,
                proxy=proxy,
            )

            try:

                for iteration in range(
                    1,
                    total_requests + 1
                ):

                    # Check whether the instance
                    # has been asked to stop.
                    if (
                        stop_event
                        and stop_event.is_set()
                    ):
                        break

                    context = browser.new_context()
                    page = context.new_page()

                    try:

                        response = page.goto(
                            url,
                            timeout=30000,
                            wait_until="load"
                        )

                        if response is None:

                            result = {
                                "success": False,
                                "status": None,
                                "url": page.url,
                                "title": page.title(),
                            }

                        else:

                            status_code = response.status

                            result = {
                                "success": status_code < 400,
                                "status": status_code,
                                "status_text": (
                                    response.status_text
                                    or "OK"
                                ),
                                "url": page.url,
                                "title": page.title(),
                            }

                        results.append(result)

                        wait_seconds = (
                            random.uniform(
                                min_sec,
                                max_sec
                            )
                            if random_wait
                            else min_sec
                        )

                        if wait_seconds > 0:

                            if stop_event:

                                stopped = stop_event.wait(
                                    wait_seconds
                                )

                                if stopped:
                                    break

                            else:

                                time.sleep(
                                    wait_seconds
                                )

                    except PlaywrightError as error:

                        results.append({
                            "success": False,
                            "error": str(error),
                        })

                    except Exception as error:

                        results.append({
                            "success": False,
                            "error": str(error),
                        })

                    finally:
                        context.close()

            finally:
                browser.close()

        return results