from concurrent.futures import Future, ThreadPoolExecutor

from core.instance import BrowserInstance


class InstanceManager:

    def __init__(self, max_workers: int = 3):
        self.instances: dict[str, BrowserInstance] = {}

        self.executor = ThreadPoolExecutor(
            max_workers=max_workers
        )

        self.futures: dict[str, Future] = {}

    def add_instance(self, instance: BrowserInstance):
        name = instance.config.name

        if name in self.instances:
            raise ValueError(
                f"Instance '{name}' already exists."
            )

        self.instances[name] = instance

    def get_instance(self, name: str) -> BrowserInstance:
        instance = self.instances.get(name)

        if instance is None:
            raise KeyError(
                f"Instance '{name}' not found."
            )

        return instance

    def start(self, name: str):
        instance = self.get_instance(name)

        if instance.status == "running":
            raise RuntimeError(
                f"Instance '{name}' is already running."
            )

        future = self.executor.submit(
            instance.start
        )

        self.futures[name] = future

        return future

    def stop(self, name: str):
        instance = self.get_instance(name)

        if instance.status != "running":
            return

        instance.stop()

        future = self.futures.get(name)

        if future is not None:
            future.result()

    def restart(self, name: str):
        instance = self.get_instance(name)

        if instance.status == "running":
            instance.stop()

            future = self.futures.get(name)

            if future is not None:
                future.result()

        future = self.executor.submit(
            instance.restart
        )

        self.futures[name] = future

        return future

    def start_all(self):
        futures = {}

        for name in self.instances:
            futures[name] = self.start(name)

        return futures

    def stop_all(self):
        for name in self.instances:
            self.stop(name)

    def list_instances(self):
        return list(self.instances.values())

    def get_status(self, name: str):
        instance = self.get_instance(name)

        return instance.status

    def get_results(self, name: str):
        instance = self.get_instance(name)

        return instance.get_results()

    def shutdown(self):
        self.stop_all()

        self.executor.shutdown(
            wait=True
        )