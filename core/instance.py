import threading

from core.browser_runner import BrowserRunner
from core.models import InstanceConfig
from core.statistics import RunStatistics


class BrowserInstance:

    def __init__(self, config: InstanceConfig):
        self.config = config
        self.runner = BrowserRunner(
            instance_name=config.name
        )

        self.status = "idle"
        self.results = []

        self.stop_event = threading.Event()

        # Execution state
        self.requested = config.total_requests
        self.executed = 0
        self.successful = 0
        self.failed = 0
        self.remaining = config.total_requests
        self.stopped_at = None

    def start(self):
        if self.status == "running":
            raise RuntimeError(
                f"Instance '{self.config.name}' is already running."
            )

        self.status = "running"
        self.results = []

        self.requested = self.config.total_requests
        self.executed = 0
        self.successful = 0
        self.failed = 0
        self.remaining = self.config.total_requests
        self.stopped_at = None

        self.stop_event.clear()

        try:
            self.results = self.runner.run(
                instance_name=self.config.name,
                url=self.config.url,
                total_requests=self.config.total_requests,

                page_wait_min=self.config.page_wait_min,
                page_wait_max=self.config.page_wait_max,

                request_wait_min=self.config.request_wait_min,
                request_wait_max=self.config.request_wait_max,

                page_timeout_seconds=self.config.page_timeout_seconds,

                random_page_wait=self.config.random_page_wait,
                random_request_wait=self.config.random_request_wait,

                proxy=self.config.proxy,
                stop_event=self.stop_event,
            )

            self._update_execution_state()

            if self.stop_event.is_set():
                self.status = "stopped"

            elif self.executed == self.requested:
                self.status = "completed"

            elif self.failed > 0:
                self.status = "failed"

            else:
                self.status = "failed"

        except Exception:
            self._update_execution_state()
            self.status = "failed"
            raise

    def _update_execution_state(self):
        self.executed = len(self.results)

        self.successful = sum(
            1
            for result in self.results
            if result.get("success") is True
        )

        self.failed = sum(
            1
            for result in self.results
            if result.get("success") is False
        )

        self.remaining = max(
            self.requested - self.executed,
            0,
        )

        if self.failed > 0:
            self.stopped_at = self.executed

    def stop(self):
        if self.status != "running":
            return

        self.stop_event.set()

    def restart(self):
        if self.status == "running":
            raise RuntimeError(
                f"Instance '{self.config.name}' is already running."
            )

        self.results = []
        self.stop_event.clear()

        self.start()

    def get_results(self):
        return self.results

    def get_statistics(self):
        return RunStatistics.calculate(
            self.results
        )

    def get_execution_state(self):
        return {
            "requested": self.requested,
            "executed": self.executed,
            "successful": self.successful,
            "failed": self.failed,
            "remaining": self.remaining,
            "stopped_at": self.stopped_at,
            "status": self.status,
        }
