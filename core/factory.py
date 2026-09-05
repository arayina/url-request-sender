from core.instance import BrowserInstance
from core.models import (
    InstanceConfig,
    TargetConfig,
)


class InstanceFactory:

    @staticmethod
    def create(
        name: str,
        url: str,
        total_requests: int,
        min_wait: float,
        max_wait: float,
        random_wait: bool = False,
        proxy=None,
    ) -> BrowserInstance:

        config = InstanceConfig(
            name=name,
            url=url,
            total_requests=total_requests,
            min_wait=min_wait,
            max_wait=max_wait,
            random_wait=random_wait,
            proxy=proxy,
        )

        return BrowserInstance(config)

    @staticmethod
    def create_many(
        targets: list[TargetConfig],
        total_requests: int,
        min_wait: float,
        max_wait: float,
        random_wait: bool = False,
    ) -> list[BrowserInstance]:

        instances = []

        for index, target in enumerate(
            targets,
            start=1,
        ):

            instance = InstanceFactory.create(
                name=f"instance-{index}",
                url=target.url,
                total_requests=total_requests,
                min_wait=min_wait,
                max_wait=max_wait,
                random_wait=random_wait,
                proxy=target.proxy,
            )

            instances.append(instance)

        return instances