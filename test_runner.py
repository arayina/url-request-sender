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
    total_requests=3,

    page_wait_min=2,
    page_wait_max=5,

    request_wait_min=5,
    request_wait_max=10,

    random_page_wait=True,
    random_request_wait=True,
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

print("\nStarting all instances...\n")

futures = manager.start_all()

for name, future in futures.items():
    future.result()


print("\nFinal status:\n")

for instance in manager.list_instances():
    print(
        f"{instance.config.name}"
        f" → "
        f"{instance.status}"
    )


print("\nResults:\n")

for instance in manager.list_instances():

    print(f"\n{instance.config.name}")

    for result in instance.get_results():
        print(result)

print("\nStatistics:")

print("\nExecution Summary:")

for instance in manager.list_instances():

    state = instance.get_execution_state()

    print(
        f"\n{instance.config.name}"
    )

    print(
        f"Requested: "
        f"{state['requested']}"
    )

    print(
        f"Executed: "
        f"{state['executed']}"
    )

    print(
        f"Successful: "
        f"{state['successful']}"
    )

    print(
        f"Failed: "
        f"{state['failed']}"
    )

    print(
        f"Remaining: "
        f"{state['remaining']}"
    )

    print(
        f"Stopped at: "
        f"{state['stopped_at']}"
    )

    print(
        f"Status: "
        f"{state['status']}"
    )

for instance in manager.list_instances():

    stats = instance.get_statistics()

    print(
        f"\n{instance.config.name}"
    )

    print(
        f"Total: {stats['total']}"
    )

    print(
        f"Success: {stats['success']}"
    )

    print(
        f"Failed: {stats['failed']}"
    )

    print(
        f"Success rate: {stats['success_rate']}%"
    )

    print(
        f"Total duration: "
        f"{stats['total_duration']}s"
    )

    print(
        f"Average duration: "
        f"{stats['average_duration']}s"
    )

manager.shutdown()
