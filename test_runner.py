from core.manager import InstanceManager


urls = [
    "https://google.com",
    "https://youtube.com",
    "https://wikipedia.org",
]


manager = InstanceManager(max_workers=3)


manager.create_instances(
    urls=urls,
    total_requests=2,
    min_wait=3,
    max_wait=3,
    random_wait=False,
)


print("Created instances:")
print()

for instance in manager.list_instances():
    print(
        instance.config.name,
        "→",
        instance.config.url,
        "→",
        instance.status,
    )


print("\nStarting all instances...\n")


futures = manager.start_all()


for name, future in futures.items():
    future.result()


print("\nFinal status:")

for instance in manager.list_instances():
    print(
        instance.config.name,
        "→",
        instance.status,
    )


manager.shutdown()