from core.browser_runner import BrowserRunner
from core.models import InstanceConfig


class BrowserInstance:

    def __init__(self, config: InstanceConfig):
        self.config = config
        self.runner = BrowserRunner()

        self.status = "idle"
        self.results = []

    def start(self):
        self.status = "running"

        try:
            self.results = self.runner.run(
                url=self.config.url,
                total_requests=self.config.total_requests,
                min_sec=self.config.min_wait,
                max_sec=self.config.max_wait,
                random_wait=self.config.random_wait,
            )

            self.status = "completed"

        except Exception:
            self.status = "failed"
            raise

    def get_results(self):
        return self.results