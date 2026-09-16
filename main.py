from core.manager import InstanceManager
from core.models import (
    ProxyConfig,
    RunConfig,
    TargetConfig,
)
from core.session import SessionStore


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
    session_store = SessionStore()

    state = session_store.load()

    if state is not None and SessionStore.is_interrupted(state):
        print("\nInterrupted run found:")

        for instance in state.get("instances") or []:
            results = instance.get("results") or []

            original_totals = (state.get("run") or {}).get("original_totals") or {}

            total = original_totals.get(instance["name"]) or len(results)

            print(
                f"- {instance['name']}"
                f" | {instance.get('url', '?')}"
                f" | {len(results)}/{total} requests"
            )

        answer = input(
            "Resume the remaining requests? (y/n): "
        ).strip().lower()

        if answer == "y":
            try:
                manager = InstanceManager.resume(
                    state,
                    max_workers=3,
                    session_store=session_store,
                )

                instances = manager.list_instances()

                if instances:
                    print(
                        f"\nResumed {len(instances)} instance(s)."
                    )

                    manager.start_all()

                    return manager

            except Exception as error:
                print(
                    f"\nResume failed: {error}"
                )

        session_store.clear()

    return InstanceManager(
        max_workers=3,
        session_store=session_store,
    )


def create_run_config() -> RunConfig:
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

    if not url:
        raise ValueError(
            "URL cannot be empty."
        )

    if not (
        url.startswith("http://")
        or url.startswith("https://")
    ):
        raise ValueError(
            "URL must start with http:// or https://"
        )

    use_proxy = input(
        "Use proxy? (y/n): "
    ).strip().lower()

    if use_proxy != "y":
        return TargetConfig(
            url=url
        )

    proxy_type = input(
        "Proxy type (http/https/socks5): "
    ).strip().lower()

    host = input(
        "Proxy host: "
    ).strip()

    port = int(
        input(
            "Proxy port: "
        ).strip()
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


def list_instances(
    manager: InstanceManager,
):
    instances = manager.list_instances()

    if not instances:
        print("\nNo instances.")
        return

    print("\nInstances:")

    for instance in instances:
        proxy = instance.config.proxy

        print(
            f"- {instance.config.name}"
            f" | {instance.config.url}"
            f" | proxy={proxy}"
            f" | status={instance.status}"
        )


def select_instance(
    manager: InstanceManager,
) -> str:

    instances = manager.list_instances()

    if not instances:
        raise RuntimeError(
            "No instances available."
        )

    list_instances(manager)

    name = input(
        "\nInstance name: "
    ).strip()

    if not name:
        raise ValueError(
            "Instance name cannot be empty."
        )

    return name


def show_results(
    manager: InstanceManager,
    name: str,
):
    results = manager.get_results(name)

    print(
        f"\nResults: {name}"
    )

    if not results:
        print("No results.")
        return

    for index, result in enumerate(
        results,
        start=1,
    ):
        print(
            f"\nRequest {index}:"
        )

        print(
            f"  Success: "
            f"{result.get('success')}"
        )

        if result.get("success"):
            print(
                f"  Status: "
                f"{result.get('status')}"
            )

            print(
                f"  Status text: "
                f"{result.get('status_text')}"
            )

            print(
                f"  URL: "
                f"{result.get('url')}"
            )

            print(
                f"  Title: "
                f"{result.get('title')}"
            )

        else:
            print(
                f"  Error: "
                f"{result.get('error')}"
            )

        print(
            f"  Duration: "
            f"{result.get('duration')}s"
        )


def show_statistics(
    manager: InstanceManager,
    name: str,
):
    instance = manager.get_instance(name)

    statistics = instance.get_statistics()

    print(
        f"\nStatistics: {name}"
    )

    print(
        f"Total: "
        f"{statistics['total']}"
    )

    print(
        f"Success: "
        f"{statistics['success']}"
    )

    print(
        f"Failed: "
        f"{statistics['failed']}"
    )

    print(
        f"Success rate: "
        f"{statistics['success_rate']:.2f}%"
    )

    print(
        f"Total duration: "
        f"{statistics['total_duration']:.3f}s"
    )

    print(
        f"Average duration: "
        f"{statistics['average_duration']:.3f}s"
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

                # --------------------------------
                # Create instance
                # --------------------------------

                if choice == "1":

                    target = create_target()

                    run_config = create_run_config()

                    instance = manager.create_instance(
                        target=target,
                        run_config=run_config,
                    )

                    print(
                        f"\nCreated: "
                        f"{instance.config.name}"
                    )

                # --------------------------------
                # List instances
                # --------------------------------

                elif choice == "2":

                    list_instances(
                        manager
                    )

                # --------------------------------
                # Start instance
                # --------------------------------

                elif choice == "3":

                    name = select_instance(
                        manager
                    )

                    manager.start(name)

                    print(
                        f"\nStarted: {name}"
                    )

                # --------------------------------
                # Start all
                # --------------------------------

                elif choice == "4":

                    manager.start_all()

                    print(
                        "\nAll instances started."
                    )

                # --------------------------------
                # Stop instance
                # --------------------------------

                elif choice == "5":

                    name = select_instance(
                        manager
                    )

                    manager.stop(name)

                    print(
                        f"\nStopped: {name}"
                    )

                # --------------------------------
                # Stop all
                # --------------------------------

                elif choice == "6":

                    manager.stop_all()

                    print(
                        "\nAll instances stopped."
                    )

                # --------------------------------
                # Restart instance
                # --------------------------------

                elif choice == "7":

                    name = select_instance(
                        manager
                    )

                    manager.restart(name)

                    print(
                        f"\nRestarted: {name}"
                    )

                # --------------------------------
                # Results
                # --------------------------------

                elif choice == "8":

                    name = select_instance(
                        manager
                    )

                    show_results(
                        manager,
                        name,
                    )

                # --------------------------------
                # Statistics
                # --------------------------------

                elif choice == "9":

                    name = select_instance(
                        manager
                    )

                    show_statistics(
                        manager,
                        name,
                    )

                # --------------------------------
                # Exit
                # --------------------------------

                elif choice == "0":

                    print(
                        "\nExiting..."
                    )

                    break

                else:

                    print(
                        "\nInvalid option."
                    )

            except ValueError as error:

                print(
                    f"\nInput error: {error}"
                )

            except KeyError as error:

                print(
                    f"\nInstance error: {error}"
                )

            except RuntimeError as error:

                print(
                    f"\nRuntime error: {error}"
                )

            except Exception as error:

                print(
                    f"\nUnexpected error: {error}"
                )

    finally:

        manager.shutdown()


if __name__ == "__main__":
    main()