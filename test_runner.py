import time

from core.manager import InstanceManager
from core.models import InstanceConfig, ProxyConfig
from core.instance import BrowserInstance


manager = InstanceManager(
    max_workers=3
)


configs = [
    InstanceConfig(
        name="instance-1",
        url="https://google.com",
        total_requests=10,
        min_wait=5,
        max_wait=5,
        random_wait=False,
        proxy=ProxyConfig(
            type="socks5",
            host="127.0.0.1",
            port=10808,
        ),
    ),

    InstanceConfig(
        name="instance-2",
        url="https://youtube.com",
        total_requests=10,
        min_wait=5,
        max_wait=5,
        random_wait=False,
        proxy=None,
    ),

    InstanceConfig(
        name="instance-3",
        url="https://wikipedia.org",
        total_requests=10,
        min_wait=5,
        max_wait=5,
        random_wait=False,
        proxy=ProxyConfig(
            type="socks5",
            host="127.0.0.1",
            port=10809,
        ),
    ),
]


for config in configs:
    manager.add_instance(
        BrowserInstance(config)
    )


print("Starting all instances...")

manager.start_all()


time.sleep(2)


print("\nStatus before stop:")

for instance in manager.list_instances():
    print(
        f"{instance.config.name}"
        f" → {instance.status}"
    )


print("\nStopping all instances...")

manager.stop_all()


print("\nFinal status:")

for instance in manager.list_instances():
    print(
        f"{instance.config.name}"
        f" → {instance.status}"
    )


manager.shutdown()