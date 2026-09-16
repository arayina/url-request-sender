"""Tests for the ProxyServer model, the
local-port collision rules, and the SSH
command the tunnel manager builds."""

import unittest

from core.models import (
    ProxyConfig,
    ProxyServer,
    find_local_port_collisions,
    validate_unique_local_ports,
)
from core.proxy_manager import (
    ProxyManager,
    mask_command,
)


def make_server(**overrides):
    defaults = dict(
        name="VPS 1",
        host="91.10.10.11",
        ssh_port=22,
        username="root",
        local_socks_port=10001,
    )
    defaults.update(overrides)
    return ProxyServer(**defaults)


class ProxyServerModelTests(unittest.TestCase):

    def test_valid_server(self):
        server = make_server()

        self.assertEqual(server.name, "VPS 1")
        self.assertEqual(server.ssh_port, 22)
        self.assertEqual(
            server.local_socks_port, 10001
        )
        self.assertTrue(server.enabled)
        self.assertIsNone(server.private_key_path)

    def test_defaults(self):
        server = ProxyServer(
            name="VPS 2", host="91.10.10.12"
        )

        self.assertEqual(server.ssh_port, 22)
        self.assertEqual(server.username, "root")
        self.assertEqual(
            server.local_socks_port, 10801
        )

    def test_rejects_empty_host(self):
        with self.assertRaises(ValueError):
            make_server(host="")

    def test_rejects_blank_host(self):
        with self.assertRaises(ValueError):
            make_server(host="   ")

    def test_rejects_empty_name(self):
        with self.assertRaises(ValueError):
            make_server(name="")

    def test_rejects_empty_username(self):
        with self.assertRaises(ValueError):
            make_server(username="")

    def test_rejects_ssh_port_zero(self):
        with self.assertRaises(ValueError):
            make_server(ssh_port=0)

    def test_rejects_ssh_port_too_high(self):
        with self.assertRaises(ValueError):
            make_server(ssh_port=65536)

    def test_rejects_local_socks_port_zero(self):
        with self.assertRaises(ValueError):
            make_server(local_socks_port=0)

    def test_rejects_local_socks_port_too_high(self):
        with self.assertRaises(ValueError):
            make_server(local_socks_port=70000)

    def test_endpoint_shows_ssh_target(self):
        server = make_server(
            username="ubuntu", ssh_port=2222
        )

        self.assertEqual(
            server.endpoint,
            "ubuntu@91.10.10.11:2222",
        )

    def test_local_proxy_is_localhost_socks5(self):
        server = make_server(local_socks_port=10007)

        proxy = server.get_local_proxy()

        self.assertIsInstance(proxy, ProxyConfig)
        self.assertEqual(proxy.type, "socks5")
        self.assertEqual(proxy.host, "127.0.0.1")
        self.assertEqual(proxy.port, 10007)

    def test_local_proxy_never_uses_the_vps_host(self):
        """The VPS is an SSH endpoint, not a
        browser proxy: the browser must always
        be pointed at the local tunnel."""

        server = make_server(host="91.10.10.11")

        proxy = server.get_local_proxy()

        self.assertNotEqual(proxy.host, server.host)


class PortCollisionTests(unittest.TestCase):

    def test_no_collision(self):
        servers = [
            make_server(name="VPS 1", local_socks_port=10001),
            make_server(name="VPS 2", local_socks_port=10002),
            make_server(name="VPS 3", local_socks_port=10003),
        ]

        self.assertEqual(
            find_local_port_collisions(servers), {}
        )

        validate_unique_local_ports(servers)

    def test_detects_collision(self):
        servers = [
            make_server(name="VPS 1", local_socks_port=10001),
            make_server(name="VPS 2", local_socks_port=10001),
        ]

        collisions = find_local_port_collisions(servers)

        self.assertEqual(
            collisions, {10001: ["VPS 1", "VPS 2"]}
        )

    def test_collision_raises_with_details(self):
        servers = [
            make_server(name="VPS 1", local_socks_port=10001),
            make_server(name="VPS 2", local_socks_port=10001),
        ]

        with self.assertRaises(ValueError) as context:
            validate_unique_local_ports(servers)

        message = str(context.exception)

        self.assertIn("10001", message)
        self.assertIn("VPS 1", message)
        self.assertIn("VPS 2", message)


class SshCommandTests(unittest.TestCase):

    def test_command_binds_socks_to_localhost(self):
        command = ProxyManager.build_ssh_command(
            make_server(local_socks_port=10001)
        )

        self.assertIn("-D", command)

        # The forward must be bound to 127.0.0.1,
        # never to 0.0.0.0: a public SOCKS proxy
        # on the VPS is exactly what this design
        # avoids.
        self.assertIn(
            "127.0.0.1:10001", command
        )

        self.assertNotIn("0.0.0.0:10001", command)

    def test_command_has_required_options(self):
        command = ProxyManager.build_ssh_command(
            make_server()
        )

        self.assertIn("-N", command)
        self.assertIn(
            "ExitOnForwardFailure=yes", command
        )
        self.assertIn("ServerAliveInterval=30", command)
        self.assertIn("ServerAliveCountMax=3", command)

    def test_command_targets_ssh_endpoint(self):
        command = ProxyManager.build_ssh_command(
            make_server(
                username="ubuntu",
                host="91.10.10.11",
                ssh_port=2222,
            )
        )

        self.assertIn("ubuntu@91.10.10.11", command)

        index = command.index("-p")

        self.assertEqual(command[index + 1], "2222")

    def test_command_uses_private_key_when_set(self):
        command = ProxyManager.build_ssh_command(
            make_server(
                private_key_path=r"C:\keys\id_ed25519"
            )
        )

        index = command.index("-i")

        self.assertEqual(
            command[index + 1],
            r"C:\keys\id_ed25519",
        )

    def test_command_omits_key_flag_without_key(self):
        command = ProxyManager.build_ssh_command(
            make_server()
        )

        self.assertNotIn("-i", command)

    def test_command_uses_batch_mode_without_password(self):
        """No password to offer: ssh must fail
        fast rather than prompt on a console
        nobody is watching."""

        command = ProxyManager.build_ssh_command(
            make_server(password=None)
        )

        self.assertIn("BatchMode=yes", command)

    def test_command_skips_batch_mode_with_password(self):
        command = ProxyManager.build_ssh_command(
            make_server(password="hunter2")
        )

        self.assertNotIn("BatchMode=yes", command)

    def test_password_never_reaches_the_command(self):
        command = ProxyManager.build_ssh_command(
            make_server(password="hunter2")
        )

        self.assertNotIn("hunter2", command)
        self.assertNotIn(
            "hunter2", " ".join(command)
        )

    def test_custom_ssh_executable(self):
        command = ProxyManager.build_ssh_command(
            make_server(),
            ssh_executable=r"C:\OpenSSH\ssh.exe",
        )

        self.assertEqual(
            command[0], r"C:\OpenSSH\ssh.exe"
        )


class MaskCommandTests(unittest.TestCase):

    def test_masks_private_key_path(self):
        command = ProxyManager.build_ssh_command(
            make_server(
                private_key_path=r"C:\keys\id_ed25519"
            )
        )

        rendered = mask_command(command)

        self.assertNotIn(
            r"C:\keys\id_ed25519", rendered
        )
        self.assertIn("<private-key>", rendered)

    def test_keeps_non_secret_parts(self):
        command = ProxyManager.build_ssh_command(
            make_server(
                private_key_path="/home/u/.ssh/id_rsa"
            )
        )

        rendered = mask_command(command)

        self.assertIn("root@91.10.10.11", rendered)
        self.assertIn("127.0.0.1:10001", rendered)

    def test_password_never_appears_in_the_masked_line(self):
        command = ProxyManager.build_ssh_command(
            make_server(password="hunter2")
        )

        self.assertNotIn(
            "hunter2", mask_command(command)
        )


if __name__ == "__main__":
    unittest.main()
