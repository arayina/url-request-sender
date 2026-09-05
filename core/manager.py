from concurrent.futures import Future, ThreadPoolExecutor

from core.factory import InstanceFactory
from core.instance import BrowserInstance
from core.models import RunConfig, TargetConfig


class InstanceManager:

    def __init__(self, max_workers: int = 3):
        self.instances: dict[str, BrowserInstance] = {}

        self.executor = ThreadPoolExecutor(
            max_workers=max_workers
        )

        self.futures: dict[str, Future] = {}

    def add_instance(
        self,
        instance: BrowserInstance,
    ):
        name = instance.config.name

        if name in self.instances:
            raise ValueError(
                f"Instance '{name}' already exists."
            )

        self.instances[name] = instance

    def remove_instance(self, name: str):
        instance = self.get_instance(name)

        if instance.status == "running":
            raise RuntimeError(
                f"Cannot remove running instance: {name}"
            )

        self.instances.pop(name)

        self.futures.pop(name, None)

    def get_instance(
        self,
        name: str,
    ) -> BrowserInstance:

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

        for name in list(self.instances):
            self.stop(name)

    def list_instances(self):

        return list(
            self.instances.values()
        )

    def get_status(self, name: str):

        instance = self.get_instance(name)

        return instance.status

    def get_results(self, name: str):

        instance = self.get_instance(name)

        return instance.get_results()

    def create_from_targets(
        self,
        targets: list[TargetConfig],
        run_config: RunConfig,
    ):

        instances = InstanceFactory.create_many(
            targets=targets,
            run_config=run_config,
        )

        for instance in instances:
            self.add_instance(instance)

        return instances

    def shutdown(self):

        self.stop_all()

        self.executor.shutdown(
            wait=True
        )
        
    def create_instance(
        self,
        target: TargetConfig,
        run_config: RunConfig,
        name: str | None = None,
    ):
        if name is None:
            name = self._generate_instance_name()

        instance = InstanceFactory.create(
            name=name,
            target=target,
            run_config=run_config,
        )

        self.add_instance(instance)

        return instance


    def _generate_instance_name(self) -> str:
        index = 1

        while f"instance-{index}" in self.instances:
            index += 1

        return f"instance-{index}"