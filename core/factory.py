from core.instance import BrowserInstance
from core.models import (
    InstanceConfig,
    TargetConfig,
    RunConfig,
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

            page_wait_min=run_config.page_wait_min,
            page_wait_max=run_config.page_wait_max,

            request_wait_min=run_config.request_wait_min,
            request_wait_max=run_config.request_wait_max,

            page_timeout_seconds=run_config.page_timeout_seconds,

            random_page_wait=run_config.random_page_wait,
            random_request_wait=run_config.random_request_wait,

            scroll_enabled=run_config.scroll_enabled,
            scroll_amount=run_config.scroll_amount,
            scroll_interval=run_config.scroll_interval,

            show_browser=run_config.show_browser,

            proxy=target.proxy,
        )

        return BrowserInstance(config)

    @staticmethod
    def create_many(
        targets: list[TargetConfig],
        run_config: RunConfig,
    ) -> list[BrowserInstance]:

        instances = []
        names = set()

        for index, target in enumerate(
            targets,
            start=1,
        ):
            name = target.name or f"instance-{index}"

            if name in names:
                raise ValueError(
                    f"Instance name '{name}' is used more than once."
                )

            names.add(name)

            instance = InstanceFactory.create(
                name=name,
                target=target,
                run_config=run_config,
            )

            instances.append(instance)

        return instances
