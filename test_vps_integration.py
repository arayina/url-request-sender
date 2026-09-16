"""Manual integration test against real VPS
servers.

This is deliberately NOT part of the normal
suite: without configuration it skips itself,
so the unit tests never need a real server or
network. It exists to answer the questions a
mock cannot — does ssh actually come up, does
traffic really leave through the VPS, and does
each VPS present its own address.

Configure it through the environment:

    VPS_TEST_HOSTS="vps1=203.0.113.10;vps2=203.0.113.11"
    VPS_TEST_USER=root
    VPS_TEST_KEY=C:\\Users\\me\\.ssh\\id_ed25519
    VPS_TEST_PORTS="vps1=10001;vps2=10002"   (optional)

Then run:

    python -m unittest test_vps_integration -v

On the VPS itself, nothing needs to be
installed and no port needs to be opened: the
tunnel is outbound SSH and the SOCKS server
lives only on 127.0.0.1 here.
"""

import os
import unittest
import urllib.request

from core.ip_check import (
    DEFAULT_IP_CHECK_ENDPOINT,
    IpCheckService,
    extract_ip,
)
from core.models import ProxyServer
from core.proxy_manager import (
    STATUS_CONNECTED,
    ProxyManager,
)


def direct_public_ip() -> str:
    """This machine's own address, fetched
    without a proxy, for comparison."""

    with urllib.request.urlopen(
        DEFAULT_IP_CHECK_ENDPOINT, timeout=15
    ) as response:
        return extract_ip(
            response.read().decode("utf-8", "replace")
        )


def parse_pairs(text: str) -> dict[str, str]:
    """Read a "name=value;name=value" setting."""

    pairs = {}

    for chunk in text.split(";"):
        chunk = chunk.strip()

        if not chunk or "=" not in chunk:
            continue

        name, value = chunk.split("=", 1)
        pairs[name.strip()] = value.strip()

    return pairs


def build_servers() -> list[ProxyServer]:
    hosts = parse_pairs(
        os.environ.get("VPS_TEST_HOSTS", "")
    )

    if not hosts:
        return []

    username = os.environ.get("VPS_TEST_USER", "root")
    key = os.environ.get("VPS_TEST_KEY") or None

    ports = parse_pairs(
        os.environ.get("VPS_TEST_PORTS", "")
    )

    servers = []

    for index, (name, host) in enumerate(
        hosts.items(), start=1
    ):
        port = ports.get(name)

        servers.append(
            ProxyServer(
                name=name,
                host=host,
                username=username,
                local_socks_port=(
                    int(port) if port else 10000 + index
                ),
                private_key_path=key,
            )
        )

    return servers


@unittest.skipUnless(
    os.environ.get("VPS_TEST_HOSTS"),
    "set VPS_TEST_HOSTS to run against real servers",
)
class RealVpsTests(unittest.TestCase):
    """Every test here needs a reachable VPS."""

    @classmethod
    def setUpClass(cls):
        cls.servers = build_servers()

        cls.manager = ProxyManager(
            servers=cls.servers,
            ip_check=IpCheckService(),
            auto_check_ip=False,
        )

        cls.public_ips = {}

        for server in cls.servers:
            connected = cls.manager.start_tunnel(server.name)

            if not connected:
                status = cls.manager.get_status(server.name)

                raise AssertionError(
                    f"{server.name} ({server.endpoint}) did not "
                    f"connect: {status.get('error')}"
                )

            cls.public_ips[server.name] = (
                cls.manager.check_public_ip(server.name)
            )

    @classmethod
    def tearDownClass(cls):
        cls.manager.shutdown()

    def test_every_tunnel_is_alive(self):
        for server in self.servers:
            self.assertTrue(
                self.manager.is_tunnel_alive(server.name),
                f"{server.name} is not alive",
            )

    def test_the_tunnel_listens_only_on_localhost(self):
        """Nothing about the SOCKS endpoint may
        be reachable from another machine."""

        for server in self.servers:
            status = self.manager.get_status(server.name)

            self.assertTrue(
                status["local_address"].startswith(
                    "127.0.0.1:"
                )
            )

    def test_traffic_leaves_through_the_vps(self):
        """The public address seen through the
        tunnel must be the VPS, not this machine."""

        direct = direct_public_ip()

        for name, public_ip in self.public_ips.items():
            self.assertNotEqual(
                public_ip,
                direct,
                f"{name} reported this machine's own address; "
                f"traffic is not going through the tunnel",
            )

    def test_each_vps_presents_its_own_address(self):
        """VPS1 → IP A and VPS2 → IP B, and they
        must differ, or the pool is not doing
        anything."""

        if len(self.public_ips) < 2:
            self.skipTest("needs at least two VPS servers")

        addresses = list(self.public_ips.values())

        self.assertEqual(
            len(set(addresses)),
            len(addresses),
            f"the VPS servers share a public address: "
            f"{self.public_ips}",
        )

    def test_status_is_connected_and_carries_the_ip(self):
        for server in self.servers:
            status = self.manager.get_status(server.name)

            self.assertEqual(
                status["status"], STATUS_CONNECTED
            )
            self.assertEqual(
                status["public_ip"],
                self.public_ips[server.name],
            )

    def test_restart_keeps_the_same_address(self):
        server = self.servers[0]

        self.assertTrue(
            self.manager.restart_tunnel(server.name)
        )

        self.assertEqual(
            self.manager.check_public_ip(server.name),
            self.public_ips[server.name],
        )

    def test_stopping_a_tunnel_closes_its_local_port(self):
        from core.proxy_manager import port_is_open

        server = self.servers[0]

        self.manager.stop_tunnel(server.name)

        self.assertFalse(
            self.manager.is_tunnel_alive(server.name)
        )
        self.assertFalse(
            port_is_open(
                "127.0.0.1", server.local_socks_port
            )
        )

        # Put it back for the remaining tests.
        self.assertTrue(
            self.manager.start_tunnel(server.name)
        )


if __name__ == "__main__":
    unittest.main()
