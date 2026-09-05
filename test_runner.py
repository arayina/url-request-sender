from core.factory import InstanceFactory
from core.manager import InstanceManager


urls = [
    "https://google.com",
    "https://youtube.com",
    "https://wikipedia.org",
]


manager = InstanceManager(
    max_workers=3
)


instances = InstanceFactory.create_many(
    urls=urls,
    total_requests=2,
    min_wait=2,
    max_wait=5,
    random_wait=True,
)


for instance in instances:
    manager.add_instance(instance)


print("Created instances:\n")

for instance in manager.list_instances():
    print(
        f"{instance.config.name}"
        f" → "
        f"{instance.config.url}"
        f" → "
        f"{instance.status}"
    )


manager.shutdown()