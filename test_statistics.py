"""Tests for run statistics and the CLI
statistics view.

RunStatistics.calculate returns a plain
dict; the CLI reads it by key. A mismatch
between the two is silent — the generic
handler in main() reports it as
"Unexpected error" — so both sides are
pinned here.
"""

import unittest

from core.instance import BrowserInstance
from core.models import InstanceConfig
from core.statistics import RunStatistics

import main


def make_results():
    return [
        {
            "success": True,
            "status": 200,
            "url": "https://example.com",
            "title": "Example",
            "duration": 1.5,
        },
        {
            "success": True,
            "status": 200,
            "url": "https://example.com",
            "title": "Example",
            "duration": 2.5,
        },
        {
            "success": False,
            "error": "net::ERR_NAME_NOT_RESOLVED",
            "duration": 0.5,
        },
    ]


def make_instance(results):
    config = InstanceConfig(
        name="instance-1",
        url="https://example.com",
        total_requests=3,
        page_wait_min=1,
        page_wait_max=2,
        request_wait_min=0,
        request_wait_max=0,
    )

    instance = BrowserInstance(config)
    instance.results = list(results)
    instance.runner.results = instance.results

    return instance


class FakeManager:
    """Stands in for InstanceManager: the CLI
    only asks it for a named instance."""

    def __init__(self, instance):
        self.instance = instance

    def get_instance(self, name):
        if name != self.instance.config.name:
            raise KeyError(f"Instance '{name}' not found.")

        return self.instance


class RunStatisticsTests(unittest.TestCase):

    def test_calculate_returns_dict(self):
        stats = RunStatistics.calculate(make_results())

        self.assertIsInstance(stats, dict)

    def test_calculate_counts_successes_and_failures(self):
        stats = RunStatistics.calculate(make_results())

        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["success"], 2)
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(stats["success_rate"], 66.67)
        self.assertEqual(stats["total_duration"], 4.5)
        self.assertEqual(stats["average_duration"], 1.5)

    def test_calculate_handles_no_results(self):
        stats = RunStatistics.calculate([])

        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["success_rate"], 0)
        self.assertEqual(stats["average_duration"], 0)


class CliStatisticsTests(unittest.TestCase):

    def test_show_statistics_reads_the_dict(self):
        """Guards the regression where the CLI
        read the statistics dict as an object
        (statistics.total) and raised
        AttributeError on menu option 9."""

        instance = make_instance(make_results())
        manager = FakeManager(instance)

        # Raises AttributeError if the CLI
        # goes back to attribute access.
        main.show_statistics(manager, "instance-1")

    def test_show_statistics_handles_no_results(self):
        instance = make_instance([])
        manager = FakeManager(instance)

        main.show_statistics(manager, "instance-1")


if __name__ == "__main__":
    unittest.main()
