"""Tests for per-URL filtering in the execution-log view."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gui.app import ALL_LOGS, RequestRunnerGUI


class FakeVar:

    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class FakeMenu:

    def __init__(self):
        self.values = None

    def configure(self, **kwargs):
        self.values = kwargs.get("values", self.values)


class FakeLogBox:

    def __init__(self):
        self.lines = []

    def configure(self, **kwargs):
        pass

    def delete(self, *args):
        self.lines = []

    def insert(self, _where, text, _tag=None):
        self.lines.append(text)

    def see(self, _where):
        pass


class FakeManager:

    def __init__(self, instances):
        self.instances = instances

    def list_instances(self):
        return self.instances


def instance(name, url):
    return SimpleNamespace(
        config=SimpleNamespace(name=name, url=url)
    )


class LogFilterTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log_dir = Path(self.tmp.name) / "logs"
        self.log_dir.mkdir()
        self.instances = [
            instance("instance-1", "https://one.example"),
            instance("instance-2", "https://two.example"),
        ]
        self.app = object.__new__(RequestRunnerGUI)
        self.app.manager = FakeManager(self.instances)
        self.app.log_filter = FakeVar(ALL_LOGS)
        self.app._log_filter_options = []
        self.app._log_filter_instances = {}
        self.app.log_filter_menu = FakeMenu()
        self.app.log_box = FakeLogBox()

        (self.log_dir / "instance-1.log").write_text(
            "one log line\n", encoding="utf-8"
        )
        (self.log_dir / "instance-2.log").write_text(
            "two log line\n", encoding="utf-8"
        )

    def refresh(self):
        with mock.patch("gui.app.Path", return_value=self.log_dir):
            self.app.refresh_logs()

    def test_selector_lists_each_url_and_the_aggregate_view(self):
        self.app._update_log_filter_options()

        self.assertEqual(
            self.app.log_filter_menu.values,
            [
                ALL_LOGS,
                "instance-1 | https://one.example",
                "instance-2 | https://two.example",
            ],
        )

    def test_selected_url_shows_only_its_own_log(self):
        self.app._update_log_filter_options()
        self.app.log_filter.set(
            "instance-2 | https://two.example"
        )

        self.refresh()

        self.assertEqual(self.app.log_box.lines, ["two log line\n"])

    def test_aggregate_view_keeps_headers_and_all_logs(self):
        self.refresh()

        output = "".join(self.app.log_box.lines)
        self.assertIn("===== instance-1.log =====", output)
        self.assertIn("one log line", output)
        self.assertIn("===== instance-2.log =====", output)
        self.assertIn("two log line", output)


if __name__ == "__main__":
    unittest.main()
