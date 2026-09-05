import threading

from core.browser_runner import BrowserRunner
from core.models import InstanceConfig
from core.statistics import RunStatistics

class BrowserInstance:

    def __init__(self, config: InstanceConfig):
        self.config = config
        self.runner = BrowserRunner(instance_name=config.name)

        self.status = "idle"
        self.results = []

        self.stop_event = threading.Event()

    def start(self):
        if self.status == "running":
            raise RuntimeError(
                f"Instance '{self.config.name}' is already running."
            )

        self.status = "running"
        self.results = []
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

                random_page_wait=self.config.random_page_wait,
                random_request_wait=self.config.random_request_wait,

                proxy=self.config.proxy,
                stop_event=self.stop_event,
            )

            if self.stop_event.is_set():
                self.status = "stopped"

            elif any(
                result.get("success") is False
                for result in self.results
            ):
                self.status = "failed"

            else:
                self.status = "completed"

        except Exception:
            self.status = "failed"
            raise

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