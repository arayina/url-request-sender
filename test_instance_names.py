"""Tests for optional user-defined instance names."""

import unittest

from core.factory import InstanceFactory
from core.models import RunConfig, TargetConfig
from core.session import SessionStore


def run_config():
    return RunConfig(
        total_requests=1,
        page_wait_min=0,
        page_wait_max=0,
        request_wait_min=0,
        request_wait_max=0,
    )


class InstanceNameTests(unittest.TestCase):

    def test_custom_name_is_used_for_the_instance(self):
        instances = InstanceFactory.create_many(
            [TargetConfig("https://one.example", name="Marketing")],
            run_config(),
        )

        self.assertEqual(instances[0].config.name, "Marketing")

    def test_blank_name_keeps_the_existing_default(self):
        instances = InstanceFactory.create_many(
            [TargetConfig("https://one.example", name="   ")],
            run_config(),
        )

        self.assertEqual(instances[0].config.name, "instance-1")

    def test_duplicate_names_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "used more than once"):
            InstanceFactory.create_many(
                [
                    TargetConfig("https://one.example", name="Ads"),
                    TargetConfig("https://two.example", name="Ads"),
                ],
                run_config(),
            )

    def test_names_round_trip_through_session_data(self):
        target = TargetConfig(
            "https://one.example", name="Campaign A"
        )

        data = SessionStore.dump_target(target)
        restored = SessionStore.load_target(data)

        self.assertEqual(restored.name, "Campaign A")
        self.assertEqual(restored.url, target.url)

    def test_name_cannot_be_used_as_a_path(self):
        with self.assertRaisesRegex(ValueError, "cannot contain"):
            TargetConfig("https://one.example", name="../outside")


if __name__ == "__main__":
    unittest.main()
