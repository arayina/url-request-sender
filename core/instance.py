import threading

from core.browser_runner import BrowserRunner
from core.models import InstanceConfig


class BrowserInstance:

    def __init__(self, config: InstanceConfig):
        self.config = config
        self.runner = BrowserRunner()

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
                url=self.config.url,
                total_requests=self.config.total_requests,
                min_sec=self.config.min_wait,
                max_sec=self.config.max_wait,
                random_wait=self.config.random_wait,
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

    def get_results(self):
        return self.results
    
    def restart(self):
        if self.status == "running":
            raise RuntimeError(
                f"Instance '{self.config.name}' is already running."
            )

        self.results = []
        self.stop_event.clear()

        self.start()