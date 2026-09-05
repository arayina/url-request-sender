from core.instance import BrowserInstance
from core.models import (
    InstanceConfig,
    RunConfig,
    TargetConfig,
)


class InstanceFactory:

    @staticmethod
    def create(
        name: str,
        target: TargetConfig,
        run_config: RunConfig,
    ) -> BrowserInstance:

        config = InstanceConfig(
            name=name,
            url=target.url,
            total_requests=run_config.total_requests,
            min_wait=run_config.min_wait,
            max_wait=run_config.max_wait,
            random_wait=run_config.random_wait,
            proxy=target.proxy,
        )

        return BrowserInstance(config)

    @staticmethod
    def create_many(
        targets: list[TargetConfig],
        run_config: RunConfig,
    ) -> list[BrowserInstance]:

        instances = []

        for index, target in enumerate(
            targets,
            start=1,
        ):

            instance = InstanceFactory.create(
                name=f"instance-{index}",
                target=target,
                run_config=run_config,
            )

            instances.append(instance)

        return instances