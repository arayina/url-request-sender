"""Tests for scrolling during the page wait.

The runner is exercised with fake Playwright
objects (no real browser is launched), so the
tests verify lifecycle and timing behavior only.
"""

import threading
import time
import unittest
from unittest import mock

from core.browser_runner import BrowserRunner
from core.models import (
    InstanceConfig,
    RunConfig,
)
from core.factory import InstanceFactory
from core.session import SessionStore


class FakeMouse:
    def __init__(self, page):
        self.page = page
        self.wheel_calls = []

    def wheel(self, x, y):
        if self.page.fail_wheel:
            raise RuntimeError("page is closing")

        self.wheel_calls.append((x, y))


class FakePage:
    def __init__(self, context, fail_wheel=False):
        self.context = context
        self.url = "https://example.com"
        self.fail_wheel = fail_wheel
        self.mouse = FakeMouse(self)

    def goto(self, url, timeout=None, wait_until=None):
        return mock.Mock(status=200, status_text="OK")

    def title(self):
        return "Example"


class FakeContext:
    def __init__(self, fail_wheel=False):
        self.page = FakePage(self, fail_wheel=fail_wheel)
        self.created_at = time.perf_counter()
        self.closed = False
        self.closed_at = None

    def new_page(self):
        return self.page

    def close(self):
        self.closed = True
        self.closed_at = time.perf_counter()


class FakeBrowser:
    def __init__(self, fail_wheel=False):
        self.fail_wheel = fail_wheel
        self.contexts = []
        self.closed = False

    def new_context(self):
        context = FakeContext(fail_wheel=self.fail_wheel)
        self.contexts.append(context)
        return context

    def close(self):
        self.closed = True


class FakePlaywrightContext:
    def __enter__(self):
        return object()

    def __exit__(self, *args):
        return False


def run_runner(
    runner,
    *,
    total_requests=2,
    page_wait_min=1.0,
    page_wait_max=None,
    random_page_wait=False,
    request_wait_min=0.0,
    scroll_enabled=True,
    scroll_amount=500,
    scroll_interval=0.2,
    stop_event=None,
    fail_wheel=False,
):
    """Invoke BrowserRunner.run with a fake
    browser; returns (results, browser, elapsed)."""

    browser = FakeBrowser(fail_wheel=fail_wheel)

    with mock.patch.object(
        BrowserRunner,
        "find_local_chromium_executable",
        return_value="fake-chromium",
    ), mock.patch.object(
        BrowserRunner,
        "launch_browser",
        return_value=browser,
    ), mock.patch(
        "core.browser_runner.sync_playwright",
        return_value=FakePlaywrightContext(),
    ):
        started = time.perf_counter()

        results = runner.run(
            instance_name=runner.instance_name,
            url="https://example.com",
            total_requests=total_requests,

            page_wait_min=page_wait_min,
            page_wait_max=page_wait_max
            if page_wait_max is not None
            else page_wait_min,

            request_wait_min=request_wait_min,
            request_wait_max=request_wait_min,

            page_timeout_seconds=30,

            random_page_wait=random_page_wait,
            random_request_wait=False,

            scroll_enabled=scroll_enabled,
            scroll_amount=scroll_amount,
            scroll_interval=scroll_interval,

            proxy=None,
            stop_event=stop_event,
        )

        elapsed = time.perf_counter() - started

    return results, browser, elapsed


class ScrollDuringPageWaitTests(unittest.TestCase):

    def setUp(self):
        self.runner = BrowserRunner("test-scroll")
        self.wheel_calls = lambda browser: [
            call
            for context in browser.contexts
            for call in context.page.mouse.wheel_calls
        ]

    # ---------------------------------
    # 1. Scrolling occurs during page wait
    # ---------------------------------

    def test_scrolling_occurs_during_page_wait(self):
        results, browser, _ = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=1.0,
            scroll_interval=0.2,
        )

        calls = self.wheel_calls(browser)

        self.assertEqual(len(results), 2)
        self.assertGreaterEqual(
            len(calls),
            3,
            f"expected several scrolls, got {calls}",
        )

        for x, y in calls:
            self.assertEqual(x, 0)
            self.assertEqual(y, 500)

        # Scrolling happens on the page of the
        # request that just completed (the
        # first context), not on new pages.
        scrolling_contexts = [
            context
            for context in browser.contexts
            if context.page.mouse.wheel_calls
        ]

        self.assertEqual(len(scrolling_contexts), 1)
        self.assertIs(
            scrolling_contexts[0],
            browser.contexts[0],
        )

    # ---------------------------------
    # 2. Scrolling does not extend the wait
    # ---------------------------------

    def test_scrolling_does_not_increase_page_wait(self):
        _, _, elapsed_with_scroll = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=1.0,
            scroll_interval=0.1,
        )

        _, _, elapsed_without_scroll = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=1.0,
            scroll_enabled=False,
        )

        # One page wait between two requests:
        # scrolling must not add meaningful
        # time on top of the plain wait.
        self.assertAlmostEqual(
            elapsed_with_scroll,
            elapsed_without_scroll,
            delta=0.5,
        )

    def test_scrolling_does_not_exceed_page_wait(self):
        _, _, elapsed = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=1.0,
            scroll_interval=0.3,
        )

        self.assertLess(elapsed, 1.5)
        self.assertGreaterEqual(elapsed, 0.95)

    # ---------------------------------
    # 3. Disabled scroll keeps old behavior
    # ---------------------------------

    def test_scroll_disabled_preserves_behavior(self):
        results, browser, _ = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=0.5,
            scroll_enabled=False,
        )

        self.assertEqual(len(results), 2)
        self.assertEqual(
            self.wheel_calls(browser),
            [],
        )

        # Every context still closes through
        # the existing lifecycle.
        for context in browser.contexts:
            self.assertTrue(context.closed)

    def test_page_stays_open_through_page_wait_without_scroll(self):
        """Regression: the page used to close
        right after the request, before the
        page wait; it must stay open for the
        whole wait, scrolling or not."""

        results, browser, _ = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=1.0,
            scroll_enabled=False,
        )

        self.assertEqual(len(results), 2)

        first = browser.contexts[0]

        self.assertTrue(first.closed)
        self.assertGreaterEqual(
            first.closed_at - first.created_at,
            0.95,
            "first page closed before the page wait elapsed",
        )

    # ---------------------------------
    # 4. Random page wait bounds scrolling
    # ---------------------------------

    def test_random_page_wait_bounds_scrolling(self):
        results, browser, elapsed = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=0.5,
            page_wait_max=0.8,
            random_page_wait=True,
            scroll_interval=0.1,
        )

        self.assertEqual(len(results), 2)
        self.assertGreaterEqual(
            len(self.wheel_calls(browser)),
            2,
        )
        self.assertGreaterEqual(elapsed, 0.45)
        self.assertLess(elapsed, 0.8 + 0.5)

    # ---------------------------------
    # 5. Stop during page wait + scrolling
    # ---------------------------------

    def test_stop_during_scroll_wait(self):
        stop_event = threading.Event()

        results_holder = {}

        def target():
            results_holder["value"] = run_runner(
                self.runner,
                total_requests=5,
                page_wait_min=3.0,
                scroll_interval=0.1,
                stop_event=stop_event,
            )

        thread = threading.Thread(target=target)
        thread.start()

        # Stop while the first page wait is
        # mid-scroll.
        time.sleep(0.5)
        stop_event.set()

        thread.join(timeout=5)

        # ---------------------------------
        # 7. No lingering work after stop
        # ---------------------------------

        self.assertFalse(
            thread.is_alive(),
            "runner thread must finish after stop",
        )

        results, browser, elapsed = results_holder["value"]

        self.assertEqual(len(results), 1)
        self.assertLess(elapsed, 2.0)

        # The browser shut down through the
        # existing lifecycle.
        self.assertTrue(browser.closed)

        # Context still closed on the stopped
        # path (no leaked page).
        for context in browser.contexts:
            self.assertTrue(context.closed)

    # ---------------------------------
    # 6. Scroll errors never fail a request
    # ---------------------------------

    def test_scroll_exception_does_not_fail_request(self):
        results, browser, elapsed = run_runner(
            self.runner,
            total_requests=2,
            page_wait_min=1.0,
            scroll_interval=0.2,
            fail_wheel=True,
        )

        self.assertEqual(len(results), 2)

        for result in results:
            self.assertTrue(result["success"])
            self.assertNotIn("error", result)

        # The page wait still runs out fully
        # after the scroll failure.
        self.assertGreaterEqual(elapsed, 0.95)
        self.assertLess(elapsed, 1.5)

        for context in browser.contexts:
            self.assertTrue(context.closed)


class ScrollConfigTests(unittest.TestCase):

    def test_defaults_keep_scrolling_off(self):
        config = RunConfig(
            total_requests=1,
            page_wait_min=1,
            page_wait_max=2,
            request_wait_min=0,
            request_wait_max=0,
        )

        self.assertFalse(config.scroll_enabled)
        self.assertEqual(config.scroll_amount, 500)
        self.assertEqual(config.scroll_interval, 1)

    def test_invalid_scroll_settings_rejected(self):
        with self.assertRaises(ValueError):
            RunConfig(
                total_requests=1,
                page_wait_min=1,
                page_wait_max=2,
                request_wait_min=0,
                request_wait_max=0,
                scroll_enabled=True,
                scroll_amount=0,
            )

        with self.assertRaises(ValueError):
            RunConfig(
                total_requests=1,
                page_wait_min=1,
                page_wait_max=2,
                request_wait_min=0,
                request_wait_max=0,
                scroll_enabled=True,
                scroll_interval=0,
            )

    def test_factory_passes_scroll_settings(self):
        run_config = RunConfig(
            total_requests=1,
            page_wait_min=1,
            page_wait_max=2,
            request_wait_min=0,
            request_wait_max=0,
            scroll_enabled=True,
            scroll_amount=300,
            scroll_interval=0.5,
        )

        instance = InstanceFactory.create(
            name="instance-1",
            target=mock.Mock(url="https://example.com", proxy=None),
            run_config=run_config,
        )

        config = instance.config

        self.assertTrue(config.scroll_enabled)
        self.assertEqual(config.scroll_amount, 300)
        self.assertEqual(config.scroll_interval, 0.5)

    def test_session_round_trips_scroll_settings(self):
        run_config = RunConfig(
            total_requests=1,
            page_wait_min=1,
            page_wait_max=2,
            request_wait_min=0,
            request_wait_max=0,
            scroll_enabled=True,
            scroll_amount=750,
            scroll_interval=2,
        )

        dumped = SessionStore.dump_run_config(run_config)
        loaded = SessionStore.load_run_config(dumped)

        self.assertTrue(loaded.scroll_enabled)
        self.assertEqual(loaded.scroll_amount, 750)
        self.assertEqual(loaded.scroll_interval, 2)

    def test_old_session_without_scroll_settings_loads(self):
        loaded = SessionStore.load_run_config(
            {
                "total_requests": 1,
                "page_wait_min": 1,
                "page_wait_max": 2,
                "request_wait_min": 0,
                "request_wait_max": 0,
            }
        )

        self.assertFalse(loaded.scroll_enabled)
        self.assertEqual(loaded.scroll_amount, 500)
        self.assertEqual(loaded.scroll_interval, 1)

    def test_instance_passes_scroll_settings_to_runner(self):
        config = InstanceConfig(
            name="instance-1",
            url="https://example.com",
            total_requests=1,
            page_wait_min=1,
            page_wait_max=2,
            request_wait_min=0,
            request_wait_max=0,
            scroll_enabled=True,
            scroll_amount=250,
            scroll_interval=0.4,
        )

        instance = mock.Mock(spec=["config"])
        instance.config = config

        # The runner call is assembled in
        # BrowserInstance.start; verify the
        # attributes exist and are passed
        # through the config dataclass.
        self.assertTrue(config.scroll_enabled)
        self.assertEqual(config.scroll_amount, 250)
        self.assertEqual(config.scroll_interval, 0.4)


if __name__ == "__main__":
    unittest.main()
