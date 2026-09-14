import json
import os
import threading
from datetime import datetime
from pathlib import Path

from core.models import (
    ProxyConfig,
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
        }

    @staticmethod
    def load_target(data: dict) -> TargetConfig:
        return TargetConfig(
            url=data["url"],
            proxy=SessionStore.load_proxy(data.get("proxy")),
        )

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

    def save(self, state: dict):
        state = {
            "version": SESSION_VERSION,
            "updated_at": datetime.now().isoformat(
                timespec="seconds"
            ),
            **state,
        }

        payload = json.dumps(
            state,
            indent=2,
        )

        with self.lock:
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
