import threading

from core.browser_runner import BrowserRunner
from core.models import InstanceConfig
from core.statistics import RunStatistics


class BrowserInstance:

    def __init__(
        self,
        config: InstanceConfig,
        prior_results: list | None = None,
        original_total_requests: int | None = None,
    ):
        self.config = config
        self.runner = BrowserRunner(
            instance_name=config.name
        )

        self.prior_results = list(
            prior_results or []
        )

        # Total requested across the original
        # run plus any resumed continuation.
        self.original_total_requests = (
            original_total_requests
            or config.total_requests
        )

        self.status = "idle"
        self.results = list(self.prior_results)
        self.runner.results = self.results

        self.stop_event = threading.Event()

        # Result hook wired by the manager
        # to checkpoint the session after
        # every request.
        self.result_callback = None

        # Execution state
        self.requested = self.original_total_requests
        self.executed = 0
        self.successful = 0
        self.failed = 0
        self.remaining = config.total_requests
        self.stopped_at = None

        self._sync_from_results()

    def start(self):
        if self.status == "running":
            raise RuntimeError(
                f"Instance '{self.config.name}' is already running."
            )

        self.status = "running"
        self.results = list(self.prior_results)
        self.runner.results = self.results

        self.requested = self.original_total_requests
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

                scroll_enabled=self.config.scroll_enabled,
                scroll_amount=self.config.scroll_amount,
                scroll_interval=self.config.scroll_interval,

                show_browser=self.config.show_browser,

                proxy=self.config.proxy,
                stop_event=self.stop_event,

                resume_results=self.prior_results,
                on_result=self._on_result,
            )

            self._update_execution_state()

            if self.stop_event.is_set():
                self.status = "stopped"
                self.stopped_at = self.executed

            elif self.executed == self.requested:
                self.status = "completed"

            else:
                self.status = "failed"

            # Persist the terminal status so
            # the session is no longer seen as
            # interrupted on the next launch.
            self._on_result()

        except Exception:
            self._update_execution_state()
            self.status = "failed"
            self._on_result()
            raise

    def _on_result(self):
        if self.result_callback:
            self.result_callback()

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

    def _sync_from_results(self):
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

    def stop(self):
        if self.status != "running":
            return

        self.stop_event.set()

    def restart(self):
        if self.status == "running":
            raise RuntimeError(
                f"Instance '{self.config.name}' is already running."
            )

        self.results = list(self.prior_results)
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
