"""Manage VPS servers as outbound gateways
over SSH dynamic SOCKS5 tunnels.

Each ProxyServer becomes one SSH process:

    ProxyServer
        ↓
    ssh -N -D 127.0.0.1:<local_socks_port>  (subprocess)
        ↓
    SOCKS5 on 127.0.0.1:<local_socks_port>
        ↓
    VPS
        ↓
    Internet

The SOCKS listener is created by ssh and
bound to 127.0.0.1 only: no public proxy is
ever exposed on the VPS.

Nothing here talks to Tkinter, and every
blocking operation (spawning, waiting for
the port, health checks) is safe to call
from a worker thread. The GUI is expected
to call these from background threads.
"""

import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from collections import deque

from core.ip_check import (
    IpCheckError,
    IpCheckService,
)
from core.models import (
    ProxyConfig,
    ProxyServer,
    validate_unique_local_ports,
)


STATUS_DISCONNECTED = "disconnected"
STATUS_CONNECTING = "connecting"
STATUS_CONNECTED = "connected"
STATUS_ERROR = "error"

DEFAULT_SSH_EXECUTABLE = "ssh"

# Bounded waits: a VPS that is unreachable
# must fail in seconds, not hang the GUI.
CONNECT_TIMEOUT_SECONDS = 15.0
PORT_POLL_SECONDS = 0.25
STOP_TIMEOUT_SECONDS = 5.0
STDERR_TAIL_LINES = 40

# Reconnect policy: bounded attempts with
# exponential backoff, never a tight loop.
MAX_RECONNECT_ATTEMPTS = 5
RECONNECT_BACKOFF_SECONDS = 2.0
MAX_RECONNECT_BACKOFF_SECONDS = 60.0
MONITOR_INTERVAL_SECONDS = 2.0

# Windows: keep ssh.exe from flashing a
# console window on every connect.
CREATE_NO_WINDOW = 0x08000000


class TunnelError(RuntimeError):
    """Raised when a tunnel cannot be started
    or stopped for a reason worth showing."""


def mask_command(command: list[str]) -> str:
    """Render a command line for logs without
    its secrets.

    The private key path is sensitive and must
    not be written to a log file, so it is
    replaced before the line is shown. No
    password ever reaches the command line:
    sshpass reads it from the environment."""

    masked = []
    hide_next = False

    for part in command:

        if hide_next:
            masked.append("<private-key>")
            hide_next = False
            continue

        if part == "-i":
            hide_next = True

        masked.append(part)

    return " ".join(masked)


class Tunnel:
    """One SSH subprocess and the state of the
    SOCKS endpoint it provides."""

    def __init__(self, server: ProxyServer):
        self.server = server

        self.process: subprocess.Popen | None = None

        self.status = STATUS_DISCONNECTED
        self.error: str | None = None
        self.public_ip: str | None = None

        # Consecutive failed connect attempts,
        # used for the bounded reconnect policy.
        self.attempts = 0

        # True while the user wants this tunnel
        # up. The monitor only reconnects while
        # it is set, so an explicit Disconnect
        # is never undone.
        self.desired_up = False

        self.next_retry_at = 0.0

        self.stderr_tail = deque(
            maxlen=STDERR_TAIL_LINES
        )

        # Reentrant: state helpers such as
        # stderr_summary() take this lock and are
        # themselves called from inside a critical
        # section (building a failure reason while
        # holding the lock). A plain Lock would
        # deadlock the monitor thread there.
        self.lock = threading.RLock()

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "name": self.server.name,
                "host": self.server.host,
                "endpoint": self.server.endpoint,
                "local_proxy": (
                    self.server.get_local_proxy()
                ),
                "local_address": (
                    f"127.0.0.1:"
                    f"{self.server.local_socks_port}"
                ),
                "status": self.status,
                "error": self.error,
                "public_ip": self.public_ip,
                "attempts": self.attempts,
                "desired_up": self.desired_up,
            }

    def stderr_summary(self) -> str | None:
        """The most useful line ssh printed, for
        showing why a tunnel failed."""

        with self.lock:
            lines = [
                line.strip()
                for line in self.stderr_tail
                if line.strip()
            ]

        if not lines:
            return None

        return lines[-1]


class ProxyManager:
    """Owns the configured VPS servers and the
    SSH tunnels that connect them."""

    def __init__(
        self,
        servers: list[ProxyServer] | None = None,
        ip_check: IpCheckService | None = None,
        ssh_executable: str = DEFAULT_SSH_EXECUTABLE,
        auto_reconnect: bool = True,
        auto_check_ip: bool = True,
        connect_timeout: float = CONNECT_TIMEOUT_SECONDS,
        on_change=None,
    ):
        self._lock = threading.RLock()

        self.servers: dict[str, ProxyServer] = {}
        self.tunnels: dict[str, Tunnel] = {}

        self.ip_check = (
            ip_check or IpCheckService()
        )

        self.ssh_executable = ssh_executable
        self.auto_reconnect = auto_reconnect
        self.auto_check_ip = auto_check_ip
        self.connect_timeout = connect_timeout

        # Called with a server name whenever its
        # state changes, so the GUI can redraw.
        self.on_change = on_change

        self._shutdown = threading.Event()
        self._monitor: threading.Thread | None = None

        self.set_servers(servers or [])

    # ---------------------------------
    # Configured servers
    # ---------------------------------

    def set_servers(
        self,
        servers: list[ProxyServer],
    ):
        """Replace the configured servers.

        Tunnels for unchanged servers are kept
        running; a server whose connection
        details changed has its tunnel stopped,
        since the old process no longer matches
        the configuration."""

        validate_unique_local_ports(servers)

        incoming = {
            server.name: server
            for server in servers
        }

        # Decide what is stale under the lock,
        # but stop the tunnels outside it: a
        # terminate can wait for the process to
        # exit, and that must not block every
        # other caller of the manager.
        with self._lock:
            stale = [
                name
                for name in self.tunnels
                if name not in incoming
                or self.servers.get(name)
                != incoming[name]
            ]

        for name in stale:
            self.stop_tunnel(name)

        with self._lock:
            # A server absent from the new list is
            # gone, not merely disconnected.
            for name in stale:
                self.servers.pop(name, None)
                self.tunnels.pop(name, None)

            for name, server in incoming.items():
                self.servers[name] = server

                self.tunnels.setdefault(
                    name,
                    Tunnel(server),
                ).server = server

    def add_server(self, server: ProxyServer):
        with self._lock:
            if server.name in self.servers:
                raise ValueError(
                    f"Proxy server '{server.name}' "
                    f"already exists."
                )

            validate_unique_local_ports(
                self.list_servers() + [server]
            )

            self.servers[server.name] = server
            self.tunnels[server.name] = Tunnel(
                server
            )

    def remove_server(self, name: str):
        """Drop a server, stopping its tunnel
        first so no ssh process is orphaned."""

        self.stop_tunnel(name)

        with self._lock:
            self.servers.pop(name, None)
            self.tunnels.pop(name, None)

    def get_server(self, name: str) -> ProxyServer:
        with self._lock:
            server = self.servers.get(name)

        if server is None:
            raise KeyError(
                f"Proxy server '{name}' not found."
            )

        return server

    def list_servers(self) -> list[ProxyServer]:
        with self._lock:
            return list(self.servers.values())

    def get_tunnel(self, name: str) -> Tunnel:
        with self._lock:
            tunnel = self.tunnels.get(name)

        if tunnel is None:
            raise KeyError(
                f"Proxy server '{name}' not found."
            )

        return tunnel

    # ---------------------------------
    # Lifecycle
    # ---------------------------------

    def start_tunnel(
        self,
        server: ProxyServer | str,
        check_ip: bool | None = None,
    ) -> bool:
        """Bring a tunnel up and wait for its
        SOCKS port. Returns True when the port
        is accepting connections.

        Blocking: call from a worker thread."""

        name = self._resolve_name(server)

        tunnel = self.get_tunnel(name)

        with tunnel.lock:
            if (
                tunnel.process is not None
                and tunnel.process.poll() is None
            ):
                tunnel.status = STATUS_CONNECTING

            tunnel.desired_up = True

        self._notify(name)

        # _connect reports every failure — a
        # missing ssh executable included — as
        # tunnel state rather than raising, so
        # the GUI has something to display.
        return self._connect(tunnel, check_ip)

    def stop_tunnel(
        self,
        server: ProxyServer | str,
    ):
        """Stop a tunnel and clear the intent to
        keep it up, so the monitor leaves it
        alone."""

        name = self._resolve_name(server)

        with self._lock:
            tunnel = self.tunnels.get(name)

        if tunnel is None:
            return

        with tunnel.lock:
            tunnel.desired_up = False

            process = tunnel.process
            tunnel.process = None

            tunnel.status = STATUS_DISCONNECTED
            tunnel.public_ip = None
            tunnel.error = None
            tunnel.attempts = 0
            tunnel.next_retry_at = 0.0

        if process is not None:
            self._terminate(process)

        self._notify(name)

    def restart_tunnel(
        self,
        server: ProxyServer | str,
        check_ip: bool | None = None,
    ) -> bool:
        name = self._resolve_name(server)

        self.stop_tunnel(name)

        return self.start_tunnel(name, check_ip)

    def is_tunnel_alive(
        self,
        server: ProxyServer | str,
    ) -> bool:
        """A tunnel is alive only when its ssh
        process is running AND the local SOCKS
        port answers: a process that is up with
        a dead forward is not usable."""

        name = self._resolve_name(server)

        with self._lock:
            tunnel = self.tunnels.get(name)

        if tunnel is None:
            return False

        with tunnel.lock:
            process = tunnel.process

        if process is None or process.poll() is not None:
            return False

        return port_is_open(
            "127.0.0.1",
            tunnel.server.local_socks_port,
            timeout=1.0,
        )

    def stop_all(self):
        """Stop every tunnel. Safe to call when
        nothing is running."""

        with self._lock:
            names = list(self.tunnels)

        for name in names:
            try:
                self.stop_tunnel(name)

            except Exception:
                # A shutdown path must not stop
                # half-way because one tunnel
                # refused to die.
                pass

    # ---------------------------------
    # Inspection
    # ---------------------------------

    def get_status(
        self,
        server: ProxyServer | str,
    ) -> dict:
        name = self._resolve_name(server)

        return self.get_tunnel(name).snapshot()

    def get_statuses(self) -> list[dict]:
        with self._lock:
            names = list(self.tunnels)

        return [
            self.get_tunnel(name).snapshot()
            for name in names
        ]

    def get_local_proxy(
        self,
        server: ProxyServer | str,
    ) -> ProxyConfig:
        """The browser-level proxy endpoint for a
        server. Available whether or not the
        tunnel is currently up."""

        return self.get_server(
            self._resolve_name(server)
        ).get_local_proxy()

    def check_public_ip(
        self,
        server: ProxyServer | str,
    ) -> str:
        """Run the IP check through this server's
        local SOCKS endpoint and record it."""

        name = self._resolve_name(server)
        tunnel = self.get_tunnel(name)

        try:
            public_ip = self.ip_check.check(
                tunnel.server.get_local_proxy()
            )

        except IpCheckError as error:
            with tunnel.lock:
                tunnel.error = str(error)

            self._notify(name)

            raise

        with tunnel.lock:
            tunnel.public_ip = public_ip

            if tunnel.status == STATUS_CONNECTED:
                tunnel.error = None

        self._notify(name)

        return public_ip

    # ---------------------------------
    # Connection internals
    # ---------------------------------

    def _connect(
        self,
        tunnel: Tunnel,
        check_ip: bool | None,
    ) -> bool:
        name = tunnel.server.name

        try:
            self._ensure_ssh_available()
            self._ensure_port_available(tunnel)

            process = self._spawn(tunnel.server)

        except TunnelError as error:
            with tunnel.lock:
                tunnel.status = STATUS_ERROR
                tunnel.error = str(error)
                tunnel.desired_up = False
                tunnel.process = None

            self._notify(name)

            return False

        reader = threading.Thread(
            target=self._read_stderr,
            args=(tunnel, process),
            daemon=True,
            name=f"tunnel-stderr-{name}",
        )

        with tunnel.lock:
            tunnel.process = process
            tunnel.status = STATUS_CONNECTING
            tunnel.error = None
            tunnel.attempts += 1

        reader.start()

        self._notify(name)

        if not self._wait_for_port(tunnel, process):
            return False

        with tunnel.lock:
            tunnel.status = STATUS_CONNECTED
            tunnel.error = None
            tunnel.attempts = 0
            tunnel.next_retry_at = 0.0

        self._notify(name)

        should_check = (
            self.auto_check_ip
            if check_ip is None
            else check_ip
        )

        if should_check:
            try:
                self.check_public_ip(name)

            except IpCheckError as error:
                # The tunnel is up but the IP could
                # not be confirmed. Report it, but
                # do not tear down a working
                # forward over a third-party
                # endpoint being unavailable.
                with tunnel.lock:
                    tunnel.error = (
                        f"IP check failed: {error}"
                    )

                self._notify(name)

        return True

    def _wait_for_port(
        self,
        tunnel: Tunnel,
        process: subprocess.Popen,
    ) -> bool:
        """Poll the local SOCKS port until ssh
        binds it, the process dies, or the
        deadline passes."""

        deadline = (
            time.monotonic() + self.connect_timeout
        )

        port = tunnel.server.local_socks_port

        while time.monotonic() < deadline:

            if self._shutdown.is_set():
                return False

            if process.poll() is not None:
                with tunnel.lock:
                    tunnel.status = STATUS_ERROR
                    tunnel.error = (
                        self._failure_reason(tunnel)
                    )

                self._notify(tunnel.server.name)

                return False

            if port_is_open(
                "127.0.0.1",
                port,
                timeout=0.5,
            ):
                return True

            time.sleep(PORT_POLL_SECONDS)

        with tunnel.lock:
            process = tunnel.process
            tunnel.process = None

            tunnel.status = STATUS_ERROR
            tunnel.error = (
                f"Timed out waiting for the SOCKS "
                f"port 127.0.0.1:{port} "
                f"({self.connect_timeout:.0f}s)."
            )

            # A forward that never opened is not
            # worth retrying on a timer: the user
            # reconnects once the cause is fixed.
            tunnel.desired_up = False

        if process is not None:
            self._terminate(process)

        self._notify(tunnel.server.name)

        return False

    def _failure_reason(self, tunnel: Tunnel) -> str:
        """Explain why ssh exited: its own last
        stderr line is far more useful than a
        bare exit code."""

        detail = tunnel.stderr_summary()

        process = tunnel.process

        code = (
            process.returncode
            if process is not None
            else None
        )

        if detail:
            return f"SSH exited ({code}): {detail}"

        return f"SSH exited unexpectedly ({code})."

    def _spawn(
        self,
        server: ProxyServer,
    ) -> subprocess.Popen:
        command = self.build_ssh_command(
            server,
            self.ssh_executable,
        )

        environment = None

        if server.password:
            # ssh cannot be handed a password
            # portably; sshpass wraps it and
            # takes the secret from the
            # environment so it never reaches
            # the process list.
            sshpass = shutil.which("sshpass")

            if sshpass is None:
                raise TunnelError(
                    "Password authentication needs "
                    "'sshpass', which was not found. "
                    "Use an SSH private key instead."
                )

            environment = dict(os.environ)
            environment["SSHPASS"] = server.password

            command = [sshpass, "-e", *command]

        options = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
            "env": environment,
        }

        if os.name == "nt":
            options["creationflags"] = (
                CREATE_NO_WINDOW
            )

        else:
            # Own process group, so a stop can
            # take down anything ssh spawned.
            options["start_new_session"] = True

        try:
            return subprocess.Popen(
                command, **options
            )

        except FileNotFoundError as error:
            raise TunnelError(
                f"SSH executable not found: "
                f"{self.ssh_executable}"
            ) from error

        except OSError as error:
            raise TunnelError(
                f"Could not start SSH: {error}"
            ) from error

    @staticmethod
    def _read_stderr(
        tunnel: Tunnel,
        process: subprocess.Popen,
    ):
        """Drain ssh's stderr so the pipe never
        fills and blocks the tunnel, keeping the
        tail for error reporting."""

        stream = process.stderr

        if stream is None:
            return

        try:
            for line in iter(stream.readline, ""):
                with tunnel.lock:
                    tunnel.stderr_tail.append(line)

        except (OSError, ValueError):
            # The process was killed while the
            # reader was blocked: nothing to do.
            pass

        finally:
            try:
                stream.close()

            except OSError:
                pass

    @staticmethod
    def _terminate(
        process: subprocess.Popen,
    ):
        """Stop an ssh process, escalating to a
        kill if it does not go quietly."""

        if process.poll() is not None:
            return

        try:
            if os.name != "nt":
                os.killpg(
                    os.getpgid(process.pid),
                    signal.SIGTERM,
                )

            else:
                process.terminate()

        except (OSError, ProcessLookupError):
            pass

        try:
            process.wait(timeout=STOP_TIMEOUT_SECONDS)
            return

        except subprocess.TimeoutExpired:
            pass

        try:
            if os.name != "nt":
                os.killpg(
                    os.getpgid(process.pid),
                    signal.SIGKILL,
                )

            else:
                process.kill()

        except (OSError, ProcessLookupError):
            pass

        try:
            process.wait(timeout=STOP_TIMEOUT_SECONDS)

        except subprocess.TimeoutExpired:
            pass

    def _ensure_ssh_available(self):
        """Fail with a clear message rather than a
        FileNotFoundError from deep inside
        Popen."""

        found = (
            shutil.which(self.ssh_executable)
            is not None
            or os.path.exists(self.ssh_executable)
        )

        if not found:
            raise TunnelError(
                f"SSH executable not found: "
                f"{self.ssh_executable}. Install "
                f"the OpenSSH client and make sure "
                f"it is on PATH."
            )

    @staticmethod
    def _ensure_port_available(tunnel: Tunnel):
        """Catch an occupied local port before
        ssh does, so the error names the port
        instead of surfacing as a dead process."""

        port = tunnel.server.local_socks_port

        if port_is_open(
            "127.0.0.1", port, timeout=0.5
        ):
            raise TunnelError(
                f"Local SOCKS port 127.0.0.1:"
                f"{port} is already in use. Pick "
                f"another port for "
                f"'{tunnel.server.name}'."
            )

    # ---------------------------------
    # Reconnect
    # ---------------------------------

    def _ensure_monitor(self):
        if not self.auto_reconnect:
            return

        with self._lock:
            if (
                self._monitor is not None
                and self._monitor.is_alive()
            ):
                return

            self._monitor = threading.Thread(
                target=self._monitor_loop,
                daemon=True,
                name="proxy-manager-monitor",
            )

            self._monitor.start()

    def _monitor_loop(self):
        """Reconnect tunnels that die while the
        user still wants them up, with bounded
        attempts and exponential backoff."""

        while not self._shutdown.wait(
            MONITOR_INTERVAL_SECONDS
        ):
            try:
                self._monitor_once()

            except Exception:
                # A monitor fault must never take
                # the application down with it.
                pass

    def _monitor_once(self):
        """One pass over the tunnels.

        A tunnel is reconnected when the user
        still wants it up, it is not healthy,
        and its next attempt is due. Attempts
        are bounded, so a VPS that stays down
        ends in Error instead of being retried
        forever.
        """

        with self._lock:
            tunnels = list(self.tunnels.values())

        now = time.monotonic()

        for tunnel in tunnels:

            process_to_reap = None
            action = None

            with tunnel.lock:

                if not tunnel.desired_up:
                    continue

                if tunnel.status == STATUS_CONNECTING:
                    continue

                process = tunnel.process

                alive = (
                    process is not None
                    and process.poll() is None
                )

                healthy = (
                    alive
                    and tunnel.status == STATUS_CONNECTED
                    and port_is_open(
                        "127.0.0.1",
                        tunnel.server.local_socks_port,
                        timeout=0.5,
                    )
                )

                if healthy:
                    tunnel.next_retry_at = 0.0
                    continue

                if (
                    tunnel.attempts
                    >= MAX_RECONNECT_ATTEMPTS
                ):
                    reason = self._failure_reason(
                        tunnel
                    )

                    tunnel.desired_up = False
                    tunnel.status = STATUS_ERROR
                    tunnel.error = (
                        f"Gave up after "
                        f"{tunnel.attempts} connect "
                        f"attempts. {reason}"
                    )

                    process_to_reap = process
                    tunnel.process = None

                    action = "gave_up"

                else:
                    if alive:
                        # Process is up but the
                        # forward is dead: reap it
                        # before the next attempt.
                        process_to_reap = process
                        tunnel.process = None

                        tunnel.error = (
                            "SOCKS port stopped "
                            "responding."
                        )

                    elif tunnel.error is None:
                        tunnel.error = (
                            self._failure_reason(tunnel)
                        )

                    tunnel.status = STATUS_DISCONNECTED

                    if tunnel.next_retry_at == 0.0:
                        tunnel.next_retry_at = (
                            now
                            + reconnect_delay(
                                tunnel.attempts
                            )
                        )

                    if now >= tunnel.next_retry_at:
                        tunnel.next_retry_at = 0.0
                        action = "retry"

            if process_to_reap is not None:
                self._terminate(process_to_reap)

            if action == "gave_up":
                self._notify(tunnel.server.name)

            elif action == "retry":
                self._notify(tunnel.server.name)

                self._connect(tunnel, None)

    # ---------------------------------
    # Helpers
    # ---------------------------------

    def _resolve_name(
        self,
        server: ProxyServer | str,
    ) -> str:
        if isinstance(server, ProxyServer):
            return server.name

        return str(server)

    def _notify(self, name: str):
        self._ensure_monitor()

        if self.on_change is None:
            return

        try:
            self.on_change(name)

        except Exception:
            # A GUI that has gone away must not
            # break the tunnel manager.
            pass

    def shutdown(self):
        """Stop every tunnel and the monitor.
        Called on application exit so no ssh
        process outlives the app."""

        self._shutdown.set()

        self.stop_all()

        monitor = self._monitor

        if (
            monitor is not None
            and monitor.is_alive()
            and monitor is not threading.current_thread()
        ):
            monitor.join(timeout=STOP_TIMEOUT_SECONDS)

    # ---------------------------------
    # Command generation
    # ---------------------------------

    @staticmethod
    def build_ssh_command(
        server: ProxyServer,
        ssh_executable: str = DEFAULT_SSH_EXECUTABLE,
    ) -> list[str]:
        """The ssh invocation for one VPS.

        -N: no remote command, just forwarding.
        -D 127.0.0.1:<port>: dynamic SOCKS5
          forwarding, bound to localhost only —
          ssh refuses to expose it publicly
          without GatewayPorts on the server.
        ExitOnForwardFailure: die instead of
          running without the forward, so a
          taken port surfaces immediately.
        ServerAliveInterval/CountMax: detect a
          dead VPS link instead of hanging.
        accept-new: record an unknown host key
          on first connect rather than blocking
          on an interactive prompt.
        """

        command = [
            ssh_executable,
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ConnectTimeout=10",
            "-o", "StrictHostKeyChecking=accept-new",
            "-N",
            "-D",
            f"127.0.0.1:{server.local_socks_port}",
            "-p", str(server.ssh_port),
        ]

        if server.private_key_path:
            command.extend(
                ["-i", server.private_key_path]
            )

        if not server.password:
            # No password to offer: fail fast
            # instead of prompting on a console
            # nobody is watching.
            command.extend(
                ["-o", "BatchMode=yes"]
            )

        command.append(
            f"{server.username}@{server.host}"
        )

        return command


def reconnect_delay(attempts: int) -> float:
    """Exponential backoff, capped: 2s, 4s,
    8s, 16s, 32s… never a tight retry loop."""

    return min(
        RECONNECT_BACKOFF_SECONDS
        * (2 ** max(attempts, 0)),
        MAX_RECONNECT_BACKOFF_SECONDS,
    )


def port_is_open(
    host: str,
    port: int,
    timeout: float = 0.5,
) -> bool:
    """True when something accepts a TCP
    connection on host:port."""

    try:
        with socket.create_connection(
            (host, port),
            timeout=timeout,
        ):
            return True

    except OSError:
        return False
