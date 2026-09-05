from concurrent.futures import ThreadPoolExecutor, Future

from core.instance import BrowserInstance
from core.models import InstanceConfig, ProxyConfig

class InstanceManager:

    def __init__(self, max_workers: int = 4):
        self.instances = {}
        self.executor = ThreadPoolExecutor(
            max_workers=max_workers
        )

    def create_instance(self, config: InstanceConfig):
        if config.name in self.instances:
            raise ValueError(
                f"Instance '{config.name}' already exists."
            )

        instance = BrowserInstance(config)

        self.instances[config.name] = instance

        return instance

    def create_instances(
        self,
        urls: list[str],
        total_requests: int,
        min_wait: float,
        max_wait: float,
        random_wait: bool = False,
        proxies: list[ProxyConfig | None] | None = None,
    ):
        created_instances = []

        if proxies is not None and len(proxies) != len(urls):
            raise ValueError(
                "Number of proxies must match number of URLs."
            )

        for index, url in enumerate(urls, start=1):

            proxy = None

            if proxies is not None:
                proxy = proxies[index - 1]

            config = InstanceConfig(
                name=f"instance-{index}",
                url=url,
                total_requests=total_requests,
                min_wait=min_wait,
                max_wait=max_wait,
                random_wait=random_wait,
                proxy=proxy,
            )

            instance = self.create_instance(config)

            created_instances.append(instance)

        return created_instances

    def get_instance(self, name: str):
        return self.instances.get(name)

    def remove_instance(self, name: str):
        if name not in self.instances:
            raise ValueError(
                f"Instance '{name}' does not exist."
            )

        del self.instances[name]

    def list_instances(self):
        return list(self.instances.values())

    def start_instance(self, name: str) -> Future:
        instance = self.get_instance(name)

        if instance is None:
            raise ValueError(
                f"Instance '{name}' does not exist."
            )

        return self.executor.submit(
            instance.start
        )

    def start_all(self):
        futures = {}

        for instance in self.instances.values():
            futures[instance.config.name] = self.executor.submit(
                instance.start
            )

        return futures

    def shutdown(self):
        self.executor.shutdown(
            wait=True
        )