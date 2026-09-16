"""Tests for the SSH tunnel manager.

Every SSH process is faked, so these tests
touch no network and no real VPS.
"""

import contextlib
import io
import sys
import unittest
from unittest import mock

from core.instance import BrowserInstance
from core.models import ProxyServer, TargetConfig
from core.factory import InstanceFactory
from core.models import RunConfig
from core.proxy_manager import (
    MAX_RECONNECT_ATTEMPTS,
    STATUS_CONNECTED,
    STATUS_DISCONNECTED,
    STATUS_ERROR,
    ProxyManager,
    Tunnel,
    reconnect_delay,
)


def make_server(name="VPS 1", port=10001, **overrides):
    defaults = dict(
        name=name,
        host="91.10.10.11",
        ssh_port=22,
        username="root",
        local_socks_port=port,
    )
    defaults.update(overrides)
    return ProxyServer(**defaults)


class FakeProcess:
    """Stands in for subprocess.Popen."""

    def __init__(
        self,
        returncode=0,
        exited=False,
        stderr="",
        on_exit=None,
    ):
        self.pid = 4242
        self.returncode = (
            returncode if exited else None
        )
        self.stderr = io.StringIO(stderr)
        self.terminated = False
        self.killed = False
        self.on_exit = on_exit

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15
        self._release()

    def kill(self):
        self.killed = True
        self.returncode = -9
        self._release()

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0

        self._release()

        return self.returncode

    def _release(self):
        """A dead ssh closes its SOCKS port."""

        if self.on_exit is not None:
            self.on_exit()


class FakeSsh:
    """A fake ssh that records commands and
    opens the requested SOCKS port."""

    def __init__(
        self,
        exit_immediately=False,
        stderr="",
    ):
        self.processes = []
        self.commands = []
        self.options = []
        self.open_ports = set()

        self.exit_immediately = exit_immediately
        self.stderr = stderr

    def popen(self, command, **kwargs):
        self.commands.append(list(command))
        self.options.append(kwargs)

        port = self.requested_port(command)

        def on_exit():
            # A dead ssh takes its forward with
            # it: the port stops accepting.
            self.open_ports.discard(port)

        process = FakeProcess(
            returncode=255,
            exited=self.exit_immediately,
            stderr=self.stderr,
            on_exit=on_exit,
        )

        self.processes.append(process)

        if not self.exit_immediately:
            self.open_ports.add(port)

        return process

    def port_is_open(
        self, host, port, timeout=0.5
    ):
        return port in self.open_ports

    def die(self, index=0):
        """Simulate a tunnel dropping."""

        self.processes[index].returncode = 255
        self.open_ports.clear()

    @staticmethod
    def requested_port(command):
        index = command.index("-D")

        return int(
            command[index + 1].split(":")[1]
        )


@contextlib.contextmanager
def patched(fake):
    """Route Popen and the port probe through
    the fake, leaving everything else real."""

    with mock.patch(
        "core.proxy_manager.subprocess.Popen",
        side_effect=fake.popen,
    ), mock.patch(
        "core.proxy_manager.port_is_open",
        side_effect=fake.port_is_open,
    ):
        yield


def make_manager(servers, **overrides):
    options = dict(
        auto_reconnect=False,
        auto_check_ip=False,
        ssh_executable=sys.executable,
        connect_timeout=1.0,
    )
    options.update(overrides)

    return ProxyManager(servers=servers, **options)


class TunnelLifecycleTests(unittest.TestCase):

    def test_start_tunnel_connects(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            started = manager.start_tunnel(server)

        self.assertTrue(started)
        self.assertEqual(len(fake.processes), 1)

        status = manager.get_status(server)

        self.assertEqual(
            status["status"], STATUS_CONNECTED
        )
        self.assertIsNone(status["error"])

    def test_start_tunnel_binds_localhost_only(self):
        server = make_server(port=10001)
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)

        command = fake.commands[0]

        self.assertIn("127.0.0.1:10001", command)

        self.assertNotIn("0.0.0.0:10001", command)

    def test_local_proxy_points_at_the_tunnel(self):
        server = make_server(port=10005)
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)

        proxy = manager.get_local_proxy(server)

        self.assertEqual(proxy.type, "socks5")
        self.assertEqual(proxy.host, "127.0.0.1")
        self.assertEqual(proxy.port, 10005)

    def test_start_tunnel_accepts_a_name(self):
        server = make_server(name="VPS 1")
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            self.assertTrue(
                manager.start_tunnel("VPS 1")
            )

    def test_start_tunnel_is_idempotent(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            manager.start_tunnel(server)

        # Already running: no second ssh process.
        self.assertEqual(len(fake.processes), 1)

    def test_stop_tunnel_terminates_the_process(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            manager.stop_tunnel(server)

        self.assertTrue(fake.processes[0].terminated)

        status = manager.get_status(server)

        self.assertEqual(
            status["status"], STATUS_DISCONNECTED
        )
        self.assertFalse(status["desired_up"])

    def test_stop_tunnel_when_not_running(self):
        server = make_server()
        manager = make_manager([server])

        # Must not raise.
        manager.stop_tunnel(server)

    def test_restart_tunnel_starts_a_new_process(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            manager.restart_tunnel(server)

        self.assertEqual(len(fake.processes), 2)
        self.assertTrue(fake.processes[0].terminated)
        self.assertEqual(
            manager.get_status(server)["status"],
            STATUS_CONNECTED,
        )

    def test_is_tunnel_alive(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)

            self.assertTrue(
                manager.is_tunnel_alive(server)
            )

            # The forward dies even though the
            # process is still running.
            fake.open_ports.clear()

            self.assertFalse(
                manager.is_tunnel_alive(server)
            )

    def test_is_tunnel_alive_false_when_process_died(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            fake.die()

            self.assertFalse(
                manager.is_tunnel_alive(server)
            )

    def test_is_tunnel_alive_false_when_never_started(self):
        server = make_server()
        manager = make_manager([server])

        self.assertFalse(
            manager.is_tunnel_alive(server)
        )

    def test_stop_all_stops_every_tunnel(self):
        servers = [
            make_server("VPS 1", 10001),
            make_server("VPS 2", 10002),
            make_server("VPS 3", 10003),
        ]
        fake = FakeSsh()
        manager = make_manager(servers)

        with patched(fake):
            for server in servers:
                manager.start_tunnel(server)

            manager.stop_all()

        self.assertEqual(len(fake.processes), 3)

        for process in fake.processes:
            self.assertTrue(process.terminated)

        for server in servers:
            self.assertEqual(
                manager.get_status(server)["status"],
                STATUS_DISCONNECTED,
            )

    def test_shutdown_leaves_no_running_processes(self):
        servers = [
            make_server("VPS 1", 10001),
            make_server("VPS 2", 10002),
        ]
        fake = FakeSsh()
        manager = make_manager(servers)

        with patched(fake):
            for server in servers:
                manager.start_tunnel(server)

            manager.shutdown()

        for process in fake.processes:
            self.assertIsNotNone(
                process.poll(),
                "an ssh process outlived shutdown",
            )

    def test_stop_all_on_an_empty_manager(self):
        manager = make_manager([])

        # Must not raise.
        manager.stop_all()


class TunnelFailureTests(unittest.TestCase):

    def test_missing_ssh_executable(self):
        server = make_server()
        manager = make_manager(
            [server],
            ssh_executable="definitely-not-ssh",
        )

        started = manager.start_tunnel(server)

        self.assertFalse(started)

        status = manager.get_status(server)

        self.assertEqual(status["status"], STATUS_ERROR)
        self.assertIn(
            "not found", status["error"]
        )

    def test_occupied_local_port(self):
        server = make_server(port=10001)
        fake = FakeSsh()

        # Something else already owns the port.
        fake.open_ports.add(10001)

        manager = make_manager([server])

        with patched(fake):
            started = manager.start_tunnel(server)

        self.assertFalse(started)

        status = manager.get_status(server)

        self.assertEqual(status["status"], STATUS_ERROR)
        self.assertIn(
            "already in use", status["error"]
        )
        self.assertIn("10001", status["error"])

        # ssh was never spawned.
        self.assertEqual(fake.processes, [])

    def test_process_exits_immediately(self):
        server = make_server()
        fake = FakeSsh(
            exit_immediately=True,
            stderr="Connection refused\n",
        )
        manager = make_manager([server])

        with patched(fake):
            started = manager.start_tunnel(server)

        self.assertFalse(started)
        self.assertEqual(
            manager.get_status(server)["status"],
            STATUS_ERROR,
        )

    def test_failure_reason_includes_ssh_stderr(self):
        manager = make_manager([])
        tunnel = Tunnel(make_server())

        tunnel.stderr_tail.append("Warning: junk\n")
        tunnel.stderr_tail.append(
            "Permission denied (publickey).\n"
        )

        reason = manager._failure_reason(tunnel)

        self.assertIn(
            "Permission denied (publickey)",
            reason,
        )

    def test_failure_reason_without_stderr(self):
        manager = make_manager([])
        tunnel = Tunnel(make_server())

        reason = manager._failure_reason(tunnel)

        self.assertIn("SSH exited", reason)

    def test_missing_password_tooling_is_reported(self):
        """ssh cannot be handed a password
        portably; without sshpass the failure
        has to name the reason."""

        server = make_server(password="hunter2")
        manager = make_manager([server])

        with mock.patch(
            "core.proxy_manager.shutil.which",
            return_value=None,
        ):
            started = manager.start_tunnel(server)

        self.assertFalse(started)

        self.assertIn(
            "sshpass",
            manager.get_status(server)["error"],
        )


class ReconnectTests(unittest.TestCase):

    def test_reconnect_delay_grows_and_is_capped(self):
        self.assertEqual(reconnect_delay(0), 2.0)
        self.assertEqual(reconnect_delay(1), 4.0)
        self.assertEqual(reconnect_delay(2), 8.0)

        # Bounded: never an aggressive loop.
        self.assertEqual(reconnect_delay(20), 60.0)

    def test_monitor_reconnects_a_dead_tunnel(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)

            fake.die()

            with mock.patch(
                "core.proxy_manager.reconnect_delay",
                return_value=0.0,
            ):
                manager._monitor_once()

        # A fresh ssh process replaced the dead
        # one and the tunnel is back up.
        self.assertEqual(len(fake.processes), 2)
        self.assertEqual(
            manager.get_status(server)["status"],
            STATUS_CONNECTED,
        )

    def test_monitor_gives_up_after_bounded_attempts(self):
        server = make_server()
        fake = FakeSsh(exit_immediately=True)
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)

            with mock.patch(
                "core.proxy_manager.reconnect_delay",
                return_value=0.0,
            ), mock.patch(
                "core.proxy_manager.MAX_RECONNECT_ATTEMPTS",
                2,
            ):
                for _ in range(6):
                    manager._monitor_once()

        status = manager.get_status(server)

        self.assertEqual(status["status"], STATUS_ERROR)
        self.assertIn(
            "Gave up after", status["error"]
        )
        self.assertFalse(status["desired_up"])

        # Bounded: attempts stopped at the cap,
        # it did not loop for every monitor pass.
        self.assertLessEqual(
            len(fake.processes),
            MAX_RECONNECT_ATTEMPTS + 1,
        )

    def test_monitor_leaves_stopped_tunnels_alone(self):
        """An explicit Disconnect must never be
        undone by the reconnect logic."""

        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            manager.stop_tunnel(server)

            with mock.patch(
                "core.proxy_manager.reconnect_delay",
                return_value=0.0,
            ):
                manager._monitor_once()
                manager._monitor_once()

        self.assertEqual(len(fake.processes), 1)

    def test_monitor_keeps_healthy_tunnels_running(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            manager._monitor_once()

        self.assertEqual(len(fake.processes), 1)
        self.assertEqual(
            manager.get_status(server)["status"],
            STATUS_CONNECTED,
        )


class ProxyRegistryTests(unittest.TestCase):

    def test_add_server(self):
        manager = make_manager([])

        manager.add_server(make_server("VPS 1", 10001))

        self.assertEqual(
            len(manager.list_servers()), 1
        )

    def test_add_server_rejects_duplicate_name(self):
        manager = make_manager(
            [make_server("VPS 1", 10001)]
        )

        with self.assertRaises(ValueError):
            manager.add_server(
                make_server("VPS 1", 10002)
            )

    def test_add_server_rejects_port_collision(self):
        manager = make_manager(
            [make_server("VPS 1", 10001)]
        )

        with self.assertRaises(ValueError):
            manager.add_server(
                make_server("VPS 2", 10001)
            )

    def test_get_server_unknown_name(self):
        manager = make_manager([])

        with self.assertRaises(KeyError):
            manager.get_server("nope")

    def test_remove_server_stops_its_tunnel(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            manager.remove_server("VPS 1")

        self.assertTrue(fake.processes[0].terminated)
        self.assertEqual(manager.list_servers(), [])

        with self.assertRaises(KeyError):
            manager.get_server("VPS 1")

    def test_set_servers_rejects_colliding_ports(self):
        manager = make_manager([])

        with self.assertRaises(ValueError):
            manager.set_servers([
                make_server("VPS 1", 10001),
                make_server("VPS 2", 10001),
            ])

    def test_set_servers_keeps_unchanged_tunnels(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)

            manager.set_servers([server])

        # Same definition: the running tunnel is
        # untouched, not needlessly restarted.
        self.assertEqual(len(fake.processes), 1)
        self.assertFalse(fake.processes[0].terminated)
        self.assertEqual(
            manager.get_status(server)["status"],
            STATUS_CONNECTED,
        )

    def test_set_servers_restarts_a_redefined_server(self):
        server = make_server()
        moved = make_server(
            host="91.10.10.99"
        )

        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)

            manager.set_servers([moved])

        # The old ssh process pointed at the old
        # host and had to go.
        self.assertTrue(fake.processes[0].terminated)
        self.assertEqual(
            manager.get_status("VPS 1")["host"],
            "91.10.10.99",
        )

    def test_set_servers_drops_removed_servers(self):
        server = make_server()
        fake = FakeSsh()
        manager = make_manager([server])

        with patched(fake):
            manager.start_tunnel(server)
            manager.set_servers([])

        self.assertTrue(fake.processes[0].terminated)
        self.assertEqual(manager.get_statuses(), [])


class FakeIpCheck:
    """Returns a per-port address, so a test
    can prove which tunnel a request used."""

    def __init__(self, mapping):
        self.mapping = mapping
        self.checked = []

    def check(self, proxy):
        self.checked.append(proxy.port)

        if isinstance(
            self.mapping.get(proxy.port),
            Exception,
        ):
            raise self.mapping[proxy.port]

        return self.mapping[proxy.port]


class HealthCheckTests(unittest.TestCase):

    def test_check_public_ip_records_the_address(self):
        server = make_server(port=10001)
        fake = FakeSsh()
        ip_check = FakeIpCheck({10001: "91.10.10.11"})

        manager = make_manager(
            [server],
            ip_check=ip_check,
            auto_check_ip=False,
        )

        with patched(fake):
            manager.start_tunnel(server)
            public_ip = manager.check_public_ip(
                server
            )

        self.assertEqual(public_ip, "91.10.10.11")
        self.assertEqual(
            manager.get_status(server)["public_ip"],
            "91.10.10.11",
        )

    def test_check_public_ip_uses_the_local_tunnel(self):
        server = make_server(port=10007)
        fake = FakeSsh()
        ip_check = FakeIpCheck({10007: "91.10.10.11"})

        manager = make_manager(
            [server],
            ip_check=ip_check,
            auto_check_ip=False,
        )

        with patched(fake):
            manager.start_tunnel(server)
            manager.check_public_ip(server)

        # The check went through the local SOCKS
        # endpoint, never straight to the VPS.
        self.assertEqual(ip_check.checked, [10007])

    def test_check_public_ip_failure_is_recorded(self):
        from core.ip_check import IpCheckError

        server = make_server(port=10001)
        fake = FakeSsh()

        ip_check = FakeIpCheck({
            10001: IpCheckError("proxy said no"),
        })

        manager = make_manager(
            [server],
            ip_check=ip_check,
            auto_check_ip=False,
        )

        with patched(fake):
            manager.start_tunnel(server)

            with self.assertRaises(IpCheckError):
                manager.check_public_ip(server)

        status = manager.get_status(server)

        self.assertIn("proxy said no", status["error"])

    def test_start_tunnel_checks_the_ip_automatically(self):
        server = make_server(port=10001)
        fake = FakeSsh()
        ip_check = FakeIpCheck({10001: "91.10.10.11"})

        manager = make_manager(
            [server],
            ip_check=ip_check,
            auto_check_ip=True,
        )

        with patched(fake):
            manager.start_tunnel(server)

        self.assertEqual(
            manager.get_status(server)["public_ip"],
            "91.10.10.11",
        )

    def test_a_failed_ip_check_does_not_drop_the_tunnel(self):
        """A third-party endpoint being down is
        not a reason to tear down a working
        forward."""

        from core.ip_check import IpCheckError

        server = make_server(port=10001)
        fake = FakeSsh()

        ip_check = FakeIpCheck({
            10001: IpCheckError("endpoint down"),
        })

        manager = make_manager(
            [server],
            ip_check=ip_check,
            auto_check_ip=True,
        )

        with patched(fake):
            started = manager.start_tunnel(server)

        status = manager.get_status(server)

        self.assertTrue(started)
        self.assertEqual(status["status"], STATUS_CONNECTED)
        self.assertIn(
            "IP check failed", status["error"]
        )


class MultiVpsIntegrationTests(unittest.TestCase):
    """The scenario the whole feature exists
    for: several VPS servers, each providing a
    different outbound IP, used at the same
    time by different targets."""

    def make_three(self):
        return [
            make_server("VPS 1", 10001, host="91.10.10.11"),
            make_server("VPS 2", 10002, host="91.10.10.22"),
            make_server("VPS 3", 10003, host="91.10.10.33"),
        ]

    def test_each_server_gets_its_own_local_proxy(self):
        servers = self.make_three()
        fake = FakeSsh()

        ip_check = FakeIpCheck({
            10001: "91.10.10.11",
            10002: "91.10.10.22",
            10003: "91.10.10.33",
        })

        manager = make_manager(
            servers, ip_check=ip_check
        )

        with patched(fake):
            for server in servers:
                manager.start_tunnel(server)

        ports = {
            manager.get_local_proxy(server).port
            for server in servers
        }

        self.assertEqual(
            ports, {10001, 10002, 10003}
        )

    def test_each_server_reports_a_different_public_ip(self):
        servers = self.make_three()
        fake = FakeSsh()

        ip_check = FakeIpCheck({
            10001: "91.10.10.11",
            10002: "91.10.10.22",
            10003: "91.10.10.33",
        })

        manager = make_manager(
            servers, ip_check=ip_check
        )

        with patched(fake):
            for server in servers:
                manager.start_tunnel(server)

        ips = [
            manager.check_public_ip(server)
            for server in servers
        ]

        self.assertEqual(len(set(ips)), 3)
        self.assertEqual(
            ips,
            ["91.10.10.11", "91.10.10.22", "91.10.10.33"],
        )

    def test_each_tunnel_runs_its_own_ssh_process(self):
        servers = self.make_three()
        fake = FakeSsh()
        manager = make_manager(servers)

        with patched(fake):
            for server in servers:
                manager.start_tunnel(server)

        self.assertEqual(len(fake.processes), 3)

        # Each ssh process forwards a different
        # port to a different host.
        forwards = {
            fake.requested_port(command)
            for command in fake.commands
        }

        self.assertEqual(
            forwards, {10001, 10002, 10003}
        )

    def test_targets_carry_their_own_vps_proxy(self):
        """The chain the browser sees: a Target
        with a distinct ProxyConfig per VPS,
        carried into its own instance."""

        servers = self.make_three()
        fake = FakeSsh()

        manager = make_manager(servers)

        with patched(fake):
            for server in servers:
                manager.start_tunnel(server)

        targets = [
            TargetConfig(
                url=f"https://example{index}.com",
                proxy=manager.get_local_proxy(server),
            )
            for index, server in enumerate(
                servers, start=1
            )
        ]

        run_config = RunConfig(
            total_requests=1,
            page_wait_min=0,
            page_wait_max=0,
            request_wait_min=0,
            request_wait_max=0,
        )

        instances = [
            InstanceFactory.create(
                name=f"instance-{index}",
                target=target,
                run_config=run_config,
            )
            for index, target in enumerate(
                targets, start=1
            )
        ]

        ports = [
            instance.config.proxy.port
            for instance in instances
        ]

        # No shared global proxy: each instance
        # owns the endpoint of its own VPS.
        self.assertEqual(ports, [10001, 10002, 10003])

        for instance in instances:
            self.assertIsInstance(
                instance, BrowserInstance
            )
            self.assertEqual(
                instance.config.proxy.host,
                "127.0.0.1",
            )


if __name__ == "__main__":
    unittest.main()
