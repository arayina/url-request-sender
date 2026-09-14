"""Tests for the "Show browser window"
toggle: config plumbing, session
round-trips, and the headless flag
reaching the browser launch."""

import unittest
from unittest import mock

from core.browser_runner import BrowserRunner
from core.factory import InstanceFactory
from core.instance import BrowserInstance
from core.models import (
    InstanceConfig,
    RunConfig,
    TargetConfig,
)
from core.session import SessionStore


def make_run_config(**overrides):
    defaults = dict(
        total_requests=1,
        page_wait_min=1,
        page_wait_max=2,
        request_wait_min=0,
        request_wait_max=0,
    )
    defaults.update(overrides)
    return RunConfig(**defaults)


class ShowBrowserConfigTests(unittest.TestCase):

    def test_default_shows_browser_window(self):
        config = make_run_config()

        self.assertTrue(config.show_browser)

    def test_factory_passes_show_browser(self):
        instance = InstanceFactory.create(
            name="instance-1",
            target=TargetConfig(url="https://example.com"),
            run_config=make_run_config(show_browser=False),
        )

        self.assertFalse(instance.config.show_browser)

    def test_instance_config_holds_show_browser(self):
        config = InstanceConfig(
            name="instance-1",
            url="https://example.com",
            total_requests=1,
            page_wait_min=1,
            page_wait_max=2,
            request_wait_min=0,
            request_wait_max=0,
            show_browser=False,
        )

        self.assertFalse(config.show_browser)


class ShowBrowserSessionTests(unittest.TestCase):

    def test_session_round_trips_show_browser(self):
        run_config = make_run_config(show_browser=False)

        dumped = SessionStore.dump_run_config(run_config)
        loaded = SessionStore.load_run_config(dumped)

        self.assertFalse(loaded.show_browser)

    def test_old_session_without_show_browser_defaults_visible(self):
        loaded = SessionStore.load_run_config(
            {
                "total_requests": 1,
                "page_wait_min": 1,
                "page_wait_max": 2,
                "request_wait_min": 0,
                "request_wait_max": 0,
            }
        )

        # Sessions saved before the toggle
        # existed ran with a visible window.
        self.assertTrue(loaded.show_browser)


class FakePlaywrightContext:
    def __enter__(self):
        return object()

    def __exit__(self, *args):
        return False


class ShowBrowserRunnerTests(unittest.TestCase):

    def test_instance_start_passes_show_browser_to_runner(self):
        config = InstanceConfig(
            name="instance-1",
            url="https://example.com",
            total_requests=1,
            page_wait_min=0,
            page_wait_max=0,
            request_wait_min=0,
            request_wait_max=0,
            show_browser=False,
        )

        with mock.patch(
            "core.instance.BrowserRunner"
        ) as runner_cls:
            instance = BrowserInstance(config)

            instance.start()

        runner_cls.return_value.run.assert_called_once()

        kwargs = (
            runner_cls.return_value.run.call_args.kwargs
        )

        self.assertFalse(kwargs["show_browser"])

    def test_launch_browser_headed_passes_headless_false(self):
        runner = BrowserRunner("test-headed")
        playwright = mock.Mock()

        with mock.patch.object(
            BrowserRunner,
            "find_local_chromium_executable",
            return_value="fake-chrome",
        ):
            runner.launch_browser(
                playwright,
                headless=False,
            )

        kwargs = (
            playwright.chromium.launch.call_args.kwargs
        )

        self.assertFalse(kwargs["headless"])

    def test_launch_browser_headless_passes_headless_true(self):
        runner = BrowserRunner("test-headless")
        playwright = mock.Mock()

        with mock.patch.object(
            BrowserRunner,
            "find_local_chromium_executable",
            return_value="fake-chrome",
        ):
            runner.launch_browser(
                playwright,
                headless=True,
            )

        kwargs = (
            playwright.chromium.launch.call_args.kwargs
        )

        self.assertTrue(kwargs["headless"])

    def test_hidden_browser_runs_headless(self):
        """The run() flow inverts the toggle:
        show_browser=False must launch the
        browser with headless=True."""

        runner = BrowserRunner("test-run")

        with mock.patch.object(
            BrowserRunner,
            "find_local_chromium_executable",
            return_value="fake-chrome",
        ), mock.patch.object(
            runner,
            "launch_browser",
        ) as launch, mock.patch(
            "core.browser_runner.sync_playwright",
            return_value=FakePlaywrightContext(),
        ):
            launch.return_value = mock.Mock(
                new_context=mock.Mock(
                    return_value=mock.Mock(
                        new_page=mock.Mock(
                            return_value=mock.Mock(
                                goto=mock.Mock(
                                    side_effect=RuntimeError(
                                        "stop early"
                                    )
                                ),
                                context=mock.Mock(),
                            )
                        ),
                    )
                )
            )

            # The very first request raises inside
            # run(); launch_browser has already been
            # called by then.
            try:
                runner.run(
                    instance_name="test-run",
                    url="https://example.com",
                    total_requests=1,
                    page_wait_min=0,
                    page_wait_max=0,
                    request_wait_min=0,
                    request_wait_max=0,
                    page_timeout_seconds=5,
                    random_page_wait=False,
                    random_request_wait=False,
                    show_browser=False,
                )
            except RuntimeError:
                pass

        launch.assert_called_once_with(
            mock.ANY,
            proxy=None,
            headless=True,
        )


if __name__ == "__main__":
    unittest.main()
