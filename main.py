from core.instance import BrowserInstance
from core.manager import InstanceManager
from core.models import ProxyConfig, RunConfig, TargetConfig


def print_menu():
    print("\n" + "=" * 40)
    print(" URL Request Sender")
    print("=" * 40)
    print("1. Create instance")
    print("2. List instances")
    print("3. Start instance")
    print("4. Start all instances")
    print("5. Stop instance")
    print("6. Stop all instances")
    print("7. Restart instance")
    print("8. Show results")
    print("9. Show statistics")
    print("0. Exit")
    print("=" * 40)


def create_manager() -> InstanceManager:
    return InstanceManager(max_workers=3)


def create_default_run_config() -> RunConfig:
    return RunConfig(
        total_requests=3,

        page_wait_min=2,
        page_wait_max=5,

        request_wait_min=2,
        request_wait_max=5,

        random_page_wait=True,
        random_request_wait=True,
    )


def create_target() -> TargetConfig:
    url = input("URL: ").strip()

    use_proxy = input(
        "Use proxy? (y/n): "
    ).strip().lower()

    if use_proxy != "y":
        return TargetConfig(
            url=url
        )

    proxy_type = input(
        "Proxy type (http/https/socks5): "
    ).strip()

    host = input(
        "Proxy host: "
    ).strip()

    port = int(
        input("Proxy port: ").strip()
    )

    username = input(
        "Proxy username (optional): "
    ).strip() or None

    password = input(
        "Proxy password (optional): "
    ).strip() or None

    proxy = ProxyConfig(
        type=proxy_type,
        host=host,
        port=port,
        username=username,
        password=password,
    )

    return TargetConfig(
        url=url,
        proxy=proxy,
    )


def list_instances(manager: InstanceManager):
    instances = manager.list_instances()

    if not instances:
        print("\nNo instances.")
        return

    print("\nInstances:")

    for instance in instances:
        print(
            f"- {instance.config.name}"
            f" | {instance.config.url}"
            f" | status={instance.status}"
        )


def show_results(
    manager: InstanceManager,
    name: str,
):
    results = manager.get_results(name)

    print(f"\nResults: {name}")

    if not results:
        print("No results.")
        return

    for index, result in enumerate(
        results,
        start=1,
    ):
        print(f"\nRequest {index}:")
        print(result)


def show_statistics(
    manager: InstanceManager,
    name: str,
):
    instance = manager.get_instance(name)

    statistics = instance.get_statistics()

    print(f"\nStatistics: {name}")
    print(f"Total: {statistics.total}")
    print(f"Success: {statistics.success}")
    print(f"Failed: {statistics.failed}")
    print(
        f"Success rate: "
        f"{statistics.success_rate:.2f}%"
    )
    print(
        f"Total duration: "
        f"{statistics.total_duration:.3f}s"
    )
    print(
        f"Average duration: "
        f"{statistics.average_duration:.3f}s"
    )


def main():
    manager = create_manager()

    try:
        while True:
            print_menu()

            choice = input(
                "Select an option: "
            ).strip()

            try:

                if choice == "1":
                    target = create_target()

                    run_config = create_default_run_config()

                    instance = manager.create_instance(
                        target=target,
                        run_config=run_config,
                    )

                    print(
                        f"\nCreated: "
                        f"{instance.config.name}"
                    )

                elif choice == "2":
                    list_instances(manager)

                elif choice == "3":
                    name = input(
                        "Instance name: "
                    ).strip()

                    manager.start(name)

                    print(
                        f"Started: {name}"
                    )

                elif choice == "4":
                    manager.start_all()

                    print(
                        "\nAll instances started."
                    )

                elif choice == "5":
                    name = input(
                        "Instance name: "
                    ).strip()

                    manager.stop(name)

                    print(
                        f"Stopped: {name}"
                    )

                elif choice == "6":
                    manager.stop_all()

                    print(
                        "\nAll instances stopped."
                    )

                elif choice == "7":
                    name = input(
                        "Instance name: "
                    ).strip()

                    manager.restart(name)

                    print(
                        f"Restarted: {name}"
                    )

                elif choice == "8":
                    name = input(
                        "Instance name: "
                    ).strip()

                    show_results(
                        manager,
                        name,
                    )

                elif choice == "9":
                    name = input(
                        "Instance name: "
                    ).strip()

                    show_statistics(
                        manager,
                        name,
                    )

                elif choice == "0":
                    print("\nExiting...")
                    break

                else:
                    print(
                        "\nInvalid option."
                    )

            except Exception as error:
                print(
                    f"\nError: {error}"
                )

    finally:
        manager.shutdown()


if __name__ == "__main__":
    main()