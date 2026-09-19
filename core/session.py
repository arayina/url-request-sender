import json
import os
import threading
from datetime import datetime
from pathlib import Path

from core.models import (
    ProxyConfig,
    ProxyServer,
    RunConfig,
    TargetConfig,
)


SESSION_VERSION = 1


class SessionStore:

    def __init__(self, path: str | Path = "data/session.json"):
        self.path = Path(path)
        self.tmp_path = self.path.with_suffix(".json.tmp")

        self.data_dir = self.path.parent
        self.data_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.lock = threading.Lock()

    # ---------------------------------
    # Serialization helpers
    # ---------------------------------

    @staticmethod
    def dump_proxy(proxy: ProxyConfig | None) -> dict | None:
        if proxy is None:
            return None

        return {
            "type": proxy.type,
            "host": proxy.host,
            "port": proxy.port,
            "username": proxy.username,
            "password": proxy.password,
        }

    @staticmethod
    def load_proxy(data: dict | None) -> ProxyConfig | None:
        if data is None:
            return None

        return ProxyConfig(
            type=data["type"],
            host=data["host"],
            port=data["port"],
            username=data.get("username"),
            password=data.get("password"),
        )

    @staticmethod
    def dump_target(target: TargetConfig) -> dict:
        return {
            "url": target.url,
            "proxy": SessionStore.dump_proxy(target.proxy),
            "name": target.name,
        }

    @staticmethod
    def load_target(data: dict) -> TargetConfig:
        return TargetConfig(
            url=data["url"],
            proxy=SessionStore.load_proxy(data.get("proxy")),
            name=data.get("name"),
        )

    # ---------------------------------
    # Proxy servers (VPS pool)
    # ---------------------------------

    @staticmethod
    def dump_proxy_server(
        server: ProxyServer,
    ) -> dict:
        """Serialize a VPS definition.

        The SSH password is deliberately NOT
        written: the supported authentication is
        a private key referenced by path, and a
        password in a session file would be a
        plaintext credential on disk.
        """

        return {
            "name": server.name,
            "host": server.host,
            "ssh_port": server.ssh_port,
            "username": server.username,
            "local_socks_port": (
                server.local_socks_port
            ),
            "private_key_path": (
                server.private_key_path
            ),
            "enabled": server.enabled,
        }

    @staticmethod
    def load_proxy_server(data: dict) -> ProxyServer:
        """Rebuild a VPS definition. Missing
        optional keys fall back to the model
        defaults, so a session written by an
        older build still loads."""

        return ProxyServer(
            name=data["name"],
            host=data["host"],
            ssh_port=data.get("ssh_port", 22),
            username=data.get("username", "root"),
            local_socks_port=data.get(
                "local_socks_port", 10801
            ),
            private_key_path=data.get(
                "private_key_path"
            ),
            enabled=data.get("enabled", True),
        )

    def load_proxy_servers(self) -> list[ProxyServer]:
        """Load the VPS pool, skipping entries
        that no longer validate rather than
        refusing to start."""

        state = self.load()

        if state is None:
            return []

        servers = []

        for entry in state.get("proxy_servers") or []:

            try:
                servers.append(
                    self.load_proxy_server(entry)
                )

            except (KeyError, TypeError, ValueError):
                continue

        return servers

    def save_proxy_servers(
        self,
        servers: list[ProxyServer],
    ):
        """Persist the VPS pool without touching
        the run state stored alongside it."""

        states = [
            self.dump_proxy_server(server)
            for server in servers
        ]

        with self.lock:
            merged = self._merged_locked(
                {"proxy_servers": states}
            )

            self._write_locked(merged)

    @staticmethod
    def dump_run_config(config: RunConfig) -> dict:
        return {
            "total_requests": config.total_requests,
            "page_wait_min": config.page_wait_min,
            "page_wait_max": config.page_wait_max,
            "request_wait_min": config.request_wait_min,
            "request_wait_max": config.request_wait_max,
            "page_timeout_seconds": config.page_timeout_seconds,
            "random_page_wait": config.random_page_wait,
            "random_request_wait": config.random_request_wait,
            "scroll_enabled": config.scroll_enabled,
            "scroll_amount": config.scroll_amount,
            "scroll_interval": config.scroll_interval,
            "show_browser": config.show_browser,
        }

    @staticmethod
    def load_run_config(data: dict) -> RunConfig:
        return RunConfig(
            total_requests=data["total_requests"],
            page_wait_min=data["page_wait_min"],
            page_wait_max=data["page_wait_max"],
            request_wait_min=data["request_wait_min"],
            request_wait_max=data["request_wait_max"],
            page_timeout_seconds=data.get("page_timeout_seconds", 30.0),
            random_page_wait=data.get("random_page_wait", True),
            random_request_wait=data.get("random_request_wait", True),
            scroll_enabled=data.get("scroll_enabled", False),
            scroll_amount=data.get("scroll_amount", 500.0),
            scroll_interval=data.get("scroll_interval", 1.0),
            show_browser=data.get("show_browser", True),
        )

    # ---------------------------------
    # Storage
    # ---------------------------------

    def exists(self) -> bool:
        return self.path.exists()

    def _load_raw_locked(self) -> dict:
        """Read the file as-is, with no version
        filtering: used to preserve sections
        this writer does not own."""

        try:
            with self.path.open(
                "r",
                encoding="utf-8",
            ) as file:
                data = json.load(file)

        except (OSError, ValueError):
            return {}

        return data if isinstance(data, dict) else {}

    def _merged_locked(self, updates: dict) -> dict:
        """Layer updates over whatever is already
        on disk.

        The run checkpoints and the VPS pool are
        written by different parts of the
        application, and each must leave the
        other's section alone: a checkpoint
        taken mid-run cannot be allowed to drop
        the configured proxy servers, and saving
        the pool must not disturb resume state.
        """

        return {
            **self._load_raw_locked(),
            **updates,
            "version": SESSION_VERSION,
            "updated_at": datetime.now().isoformat(
                timespec="seconds"
            ),
        }

    def _write_locked(self, state: dict):
        payload = json.dumps(
            state,
            indent=2,
        )

        # Atomic write: a power cut mid-write
        # leaves the previous snapshot intact.
        with self.tmp_path.open(
            "w",
            encoding="utf-8",
        ) as file:
            file.write(payload)

        os.replace(
            self.tmp_path,
            self.path,
        )

    def save(self, state: dict):
        with self.lock:
            self._write_locked(
                self._merged_locked(state)
            )

    def load(self) -> dict | None:
        if not self.path.exists():
            return None

        try:
            with self.path.open(
                "r",
                encoding="utf-8",
            ) as file:
                state = json.load(file)

            if state.get("version") != SESSION_VERSION:
                return None

            return state

        except (OSError, ValueError):
            # Corrupt or truncated file:
            # treat as no session.
            return None

    def clear(self):
        with self.lock:
            for path in (self.path, self.tmp_path):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass

    @staticmethod
    def is_interrupted(state: dict | None) -> bool:
        if state is None:
            return False

        instances = state.get("instances") or []

        return any(
            instance.get("status") == "running"
            for instance in instances
        )
