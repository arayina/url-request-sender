"""Tests for persisting the VPS pool, and
for the guarantee that proxy servers and run
state can be written independently without
either dropping the other.
"""

import json
import os
import tempfile
import unittest

from core.models import ProxyServer
from core.session import SessionStore


def make_server(**overrides):
    defaults = dict(
        name="VPS 1",
        host="91.10.10.11",
        ssh_port=2222,
        username="ubuntu",
        local_socks_port=10001,
        private_key_path=r"C:\keys\id_ed25519",
        enabled=True,
    )
    defaults.update(overrides)
    return ProxyServer(**defaults)


class SessionProxyServerTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(
            self.tmp.name, "data", "session.json"
        )
        self.store = SessionStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip(self):
        server = make_server()

        self.store.save_proxy_servers([server])

        loaded = self.store.load_proxy_servers()

        self.assertEqual(len(loaded), 1)

        restored = loaded[0]

        self.assertEqual(restored.name, "VPS 1")
        self.assertEqual(restored.host, "91.10.10.11")
        self.assertEqual(restored.ssh_port, 2222)
        self.assertEqual(restored.username, "ubuntu")
        self.assertEqual(
            restored.local_socks_port, 10001
        )
        self.assertEqual(
            restored.private_key_path,
            r"C:\keys\id_ed25519",
        )
        self.assertTrue(restored.enabled)

    def test_multiple_servers_round_trip(self):
        servers = [
            make_server(name="VPS 1", local_socks_port=10001),
            make_server(name="VPS 2", local_socks_port=10002),
            make_server(name="VPS 3", local_socks_port=10003),
        ]

        self.store.save_proxy_servers(servers)

        loaded = self.store.load_proxy_servers()

        self.assertEqual(
            [server.name for server in loaded],
            ["VPS 1", "VPS 2", "VPS 3"],
        )

        self.assertEqual(
            [server.local_socks_port for server in loaded],
            [10001, 10002, 10003],
        )

    def test_enabled_state_round_trips(self):
        self.store.save_proxy_servers([
            make_server(enabled=False)
        ])

        loaded = self.store.load_proxy_servers()

        self.assertFalse(loaded[0].enabled)

    def test_password_is_never_written(self):
        """A password in the session file would
        be a plaintext credential on disk."""

        server = make_server(password="hunter2")

        self.store.save_proxy_servers([server])

        raw = self.store.path.read_text(
            encoding="utf-8"
        )

        self.assertNotIn("hunter2", raw)
        self.assertNotIn("password", raw)

    def test_password_is_not_restored(self):
        self.store.save_proxy_servers([
            make_server(password="hunter2")
        ])

        loaded = self.store.load_proxy_servers()

        self.assertIsNone(loaded[0].password)

    def test_a_hand_written_password_is_ignored(self):
        """Even if one appears in the file, the
        pool never loads a plaintext secret."""

        state = {
            "version": 1,
            "proxy_servers": [
                {
                    "name": "VPS 1",
                    "host": "91.10.10.11",
                    "password": "hunter2",
                }
            ],
        }

        self.store.path.write_text(
            json.dumps(state), encoding="utf-8"
        )

        loaded = self.store.load_proxy_servers()

        self.assertIsNone(loaded[0].password)

    def test_missing_optional_keys_use_defaults(self):
        state = {
            "version": 1,
            "proxy_servers": [
                {"name": "VPS 1", "host": "91.10.10.11"}
            ],
        }

        self.store.path.write_text(
            json.dumps(state), encoding="utf-8"
        )

        loaded = self.store.load_proxy_servers()

        self.assertEqual(loaded[0].ssh_port, 22)
        self.assertEqual(loaded[0].username, "root")
        self.assertEqual(loaded[0].local_socks_port, 10801)
        self.assertTrue(loaded[0].enabled)

    def test_invalid_entries_are_skipped(self):
        """A hand-edited file must not stop the
        application from starting."""

        state = {
            "version": 1,
            "proxy_servers": [
                make_server_dict(),
                {"name": "broken", "host": ""},
                {"name": "bad port", "host": "1.2.3.4",
                 "local_socks_port": 99999},
                {"host": "missing-a-name"},
                "not-a-dict",
            ],
        }

        self.store.path.write_text(
            json.dumps(state), encoding="utf-8"
        )

        loaded = self.store.load_proxy_servers()

        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].name, "VPS 1")

    def test_no_session_returns_empty_pool(self):
        self.assertEqual(
            self.store.load_proxy_servers(), []
        )

    def test_version_mismatch_returns_empty_pool(self):
        self.store.path.write_text(
            json.dumps({
                "version": 99,
                "proxy_servers": [make_server_dict()],
            }),
            encoding="utf-8",
        )

        self.assertEqual(
            self.store.load_proxy_servers(), []
        )

    def test_corrupt_file_returns_empty_pool(self):
        self.store.path.write_text(
            "{not json", encoding="utf-8"
        )

        self.assertEqual(
            self.store.load_proxy_servers(), []
        )

    def test_write_is_atomic(self):
        self.store.save_proxy_servers([make_server()])

        self.assertFalse(
            self.store.tmp_path.exists(),
            "the temporary file was left behind",
        )


class SessionMergeTests(unittest.TestCase):
    """Run checkpoints and the VPS pool are
    written by different parts of the
    application; neither may clobber the
    other."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(
            self.tmp.name, "data", "session.json"
        )
        self.store = SessionStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_saving_the_pool_keeps_run_state(self):
        self.store.save({
            "instances": [
                {
                    "name": "instance-1",
                    "url": "https://example.com",
                    "status": "running",
                    "results": [],
                }
            ],
            "run": {
                "targets": [
                    {"url": "https://example.com",
                     "proxy": None}
                ],
            },
        })

        self.store.save_proxy_servers([make_server()])

        state = self.store.load()

        self.assertEqual(
            len(state["instances"]), 1
        )
        self.assertEqual(
            state["run"]["targets"][0]["url"],
            "https://example.com",
        )

        # And the pool is there too.
        self.assertEqual(
            len(self.store.load_proxy_servers()), 1
        )

    def test_checkpoint_keeps_the_pool(self):
        """The manager's per-request checkpoint
        writes only its own sections."""

        self.store.save_proxy_servers([
            make_server(),
            make_server(
                name="VPS 2", local_socks_port=10002
            ),
        ])

        self.store.save({
            "instances": [
                {
                    "name": "instance-1",
                    "url": "https://example.com",
                    "status": "running",
                    "results": [],
                }
            ],
        })

        loaded = self.store.load_proxy_servers()

        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[1].name, "VPS 2")

    def test_repeated_checkpoints_do_not_duplicate(self):
        self.store.save_proxy_servers([make_server()])

        for _ in range(5):
            self.store.save({
                "instances": [
                    {
                        "name": "instance-1",
                        "url": "https://example.com",
                        "status": "running",
                        "results": [],
                    }
                ],
            })

        self.assertEqual(
            len(self.store.load_proxy_servers()), 1
        )

    def test_interrupted_detection_still_works(self):
        """The existing crash-recovery contract
        is unchanged by the merge."""

        self.store.save_proxy_servers([make_server()])

        self.store.save({
            "instances": [
                {
                    "name": "instance-1",
                    "url": "https://example.com",
                    "status": "running",
                    "results": [],
                }
            ],
        })

        self.assertTrue(
            SessionStore.is_interrupted(
                self.store.load()
            )
        )

    def test_clear_removes_both(self):
        self.store.save_proxy_servers([make_server()])

        self.store.clear()

        self.assertIsNone(self.store.load())
        self.assertEqual(
            self.store.load_proxy_servers(), []
        )


def make_server_dict():
    return {
        "name": "VPS 1",
        "host": "91.10.10.11",
        "ssh_port": 22,
        "username": "root",
        "local_socks_port": 10001,
        "private_key_path": None,
        "enabled": True,
    }


if __name__ == "__main__":
    unittest.main()
