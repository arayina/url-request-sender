"""Tests for logging the browser's public egress IP."""

import unittest
from unittest import mock

from core.browser_runner import BrowserRunner
from core.models import ProxyConfig


class FakeResponse:

    def __init__(self, status=200):
        self.status = status


class FakePage:

    def __init__(self, content="198.51.100.8", status=200):
        self._content = content
        self._status = status
        self.goto_calls = []

    def goto(self, *args, **kwargs):
        self.goto_calls.append((args, kwargs))
        return FakeResponse(self._status)

    def content(self):
        return self._content


class FakeContext:

    def __init__(self, page):
        self.page = page
        self.closed = False

    def new_page(self):
        return self.page

    def close(self):
        self.closed = True


class FakeBrowser:

    def __init__(self, context):
        self.context = context

    def new_context(self):
        return self.context


class PublicIpLoggingTests(unittest.TestCase):

    def make_runner(self):
        runner = BrowserRunner("ip-log-test")
        runner.logger = mock.Mock()
        return runner

    def test_logs_the_ip_seen_by_the_browser(self):
        page = FakePage("198.51.100.8")
        runner = self.make_runner()

        runner._log_public_ip(
            page,
            page_timeout_seconds=12.5,
            proxy=None,
        )

        runner.logger.info.assert_called_once_with(
            "Public egress IP → 198.51.100.8 | direct connection"
        )
        self.assertEqual(page.goto_calls[0][0][0], "https://api.ipify.org")
        self.assertEqual(page.goto_calls[0][1]["timeout"], 12500)

    def test_identifies_the_proxy_route_without_logging_credentials(self):
        page = FakePage("203.0.113.19")
        runner = self.make_runner()
        proxy = ProxyConfig(
            type="socks5",
            host="127.0.0.1",
            port=10001,
            username="user",
            password="secret",
        )

        runner._log_public_ip(
            page,
            page_timeout_seconds=5,
            proxy=proxy,
        )

        message = runner.logger.info.call_args.args[0]
        self.assertIn("203.0.113.19", message)
        self.assertIn("proxy=socks5://127.0.0.1:10001", message)
        self.assertNotIn("secret", message)

    def test_ip_check_failure_warns_and_does_not_raise(self):
        page = FakePage("not an IP")
        runner = self.make_runner()

        runner._log_public_ip(
            page,
            page_timeout_seconds=5,
            proxy=None,
        )

        runner.logger.warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()
