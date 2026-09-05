from core.manager import InstanceManager
from core.models import (
    ProxyConfig,
    TargetConfig,
    RunConfig,
)


targets = [
    TargetConfig(
        url="https://google.com",
        proxy=ProxyConfig(
            type="socks5",
            host="127.0.0.1",
            port=10808,
        ),
    ),

    TargetConfig(
        url="https://youtube.com",
        proxy=None,
    ),

    TargetConfig(
        url="https://wikipedia.org",
        proxy=ProxyConfig(
            type="socks5",
            host="127.0.0.1",
            port=10809,
        ),
    ),
]


run_config = RunConfig(
    total_requests=2,
    min_wait=2,
    max_wait=5,
    random_wait=True,
)


manager = InstanceManager(
    max_workers=3
)


manager.create_from_targets(
    targets=targets,
    run_config=run_config,
)


print("Created instances:\n")

for instance in manager.list_instances():

    print(
        f"{instance.config.name}"
        f" → "
        f"{instance.config.url}"
        f" → "
        f"{instance.config.proxy}"
    )
    
print("\nBefore removal:")

for instance in manager.list_instances():
    print(
        f"{instance.config.name}"
        f" → "
        f"{instance.config.url}"
    )


print("\nRemoving instance-2...")

manager.remove_instance("instance-2")


print("\nAfter removal:")

for instance in manager.list_instances():
    print(
        f"{instance.config.name}"
        f" → "
        f"{instance.config.url}"
    )


manager.shutdown()