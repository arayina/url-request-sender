from concurrent.futures import Future, ThreadPoolExecutor

from core.factory import InstanceFactory
from core.instance import BrowserInstance
from core.models import RunConfig, TargetConfig
from core.session import SessionStore


def _find_target(
    targets: list[TargetConfig],
    url: str | None,
) -> TargetConfig | None:
    if url is None:
        return None

    for target in targets:
        if target.url == url:
            return target

    return None


class InstanceManager:

    def __init__(
        self,
        max_workers: int = 3,
        session_store: SessionStore | None = None,
        warp: dict | None = None,
        original_totals: dict[str, int] | None = None,
    ):
        self.instances: dict[str, BrowserInstance] = {}

        self.executor = ThreadPoolExecutor(
            max_workers=max_workers
        )

        self.futures: dict[str, Future] = {}

        # Session persistence (optional):
        # checkpoints are written after every
        # completed request so an interrupted
        # run can be resumed.
        self.session_store = session_store
        self.warp = warp

        # name -> requested total across the
        # original run plus resumed continuations
        self._original_totals = dict(
            original_totals or {}
        )

        self.targets: list[TargetConfig] = []
        self.run_config: RunConfig | None = None

    def _attach_session(self, instance: BrowserInstance):
        if self.session_store is None:
            return

        original = self._original_totals.get(
            instance.config.name
        )

        if original is not None:
            instance.original_total_requests = original
            instance.requested = original

        instance.result_callback = self._checkpoint

    def add_instance(
        self,
        instance: BrowserInstance,
    ):
        name = instance.config.name

        if name in self.instances:
            raise ValueError(
                f"Instance '{name}' already exists."
            )

        self.instances[name] = instance
        self._attach_session(instance)

    def _checkpoint(self):
        if self.session_store is None:
            return

        try:
            self.session_store.save(
                self._build_state()
            )
        except OSError:
            # A failed checkpoint must
            # never kill the run.
            pass

    def save_session(self):
        """Persist the current state with
        terminal statuses (called when the
        run finishes or is stopped)."""
        if self.session_store is None:
            return

        self._checkpoint()

    def _build_state(self) -> dict:
        instances = []

        for name in self.instances:
            instance = self.instances[name]

            results = (
                instance.runner.results
                if instance.runner.results
                else instance.results
            )

            instances.append(
                {
                    "name": name,
                    "url": instance.config.url,
                    "status": instance.status,
                    "results": list(results),
                }
            )

        state = {
            "instances": instances,
        }

        if self.targets or self.run_config:
            state["run"] = {
                "targets": [
                    SessionStore.dump_target(
                        target
                    )
                    for target in self.targets
                ],
                "run_config": (
                    SessionStore.dump_run_config(
                        self.run_config
                    )
                    if self.run_config
                    else None
                ),
                "warp": self.warp,
                "original_totals": (
                    dict(self._original_totals)
                    if self._original_totals
                    else None
                ),
            }

        return state

    def remove_instance(self, name: str):
        instance = self.get_instance(name)

        if instance.status == "running":
            raise RuntimeError(
                f"Cannot remove running instance: {name}"
            )

        self.instances.pop(name)

        self.futures.pop(name, None)

    def get_instance(
        self,
        name: str,
    ) -> BrowserInstance:

        instance = self.instances.get(name)

        if instance is None:
            raise KeyError(
                f"Instance '{name}' not found."
            )

        return instance

    def start(self, name: str):

        instance = self.get_instance(name)

        if instance.status == "running":
            raise RuntimeError(
                f"Instance '{name}' is already running."
            )

        if (
            instance.status == "completed"
            and len(instance.results)
            >= instance.original_total_requests
        ):
            # Fully executed in a previous
            # (resumed) run: nothing to start.
            return None

        # Persist the running state before
        # the first request so a crash during
        # launch is also detected on resume.
        self._checkpoint()

        future = self.executor.submit(
            instance.start
        )

        self.futures[name] = future

        return future

    def stop(self, name: str):

        instance = self.get_instance(name)

        if instance.status != "running":
            return

        instance.stop()

        future = self.futures.get(name)

        if future is not None:
            future.result()

        self._checkpoint()

    def restart(self, name: str):

        instance = self.get_instance(name)

        if instance.status == "running":
            instance.stop()

            future = self.futures.get(name)

            if future is not None:
                future.result()

        future = self.executor.submit(
            instance.restart
        )

        self.futures[name] = future

        return future

    def start_all(self):

        futures = {}

        for name in self.instances:
            future = self.start(name)

            if future is not None:
                futures[name] = future

        return futures

    def stop_all(self):

        for name in list(self.instances):
            self.stop(name)

        # Rewrite the session with the
        # terminal "stopped" statuses.
        self.save_session()

    def list_instances(self):

        return list(
            self.instances.values()
        )

    def get_status(self, name: str):

        instance = self.get_instance(name)

        return instance.status

    def get_results(self, name: str):

        instance = self.get_instance(name)

        return instance.get_results()

    def create_from_targets(
        self,
        targets: list[TargetConfig],
        run_config: RunConfig,
    ):

        self.targets = list(targets)
        self.run_config = run_config

        # Persist the fresh run before it
        # starts, so its config is saved even
        # if nothing has executed yet.
        self._checkpoint()

        instances = InstanceFactory.create_many(
            targets=targets,
            run_config=run_config,
        )

        for instance in instances:
            self._original_totals[
                instance.config.name
            ] = run_config.total_requests

        for instance in instances:
            self.add_instance(instance)

        return instances

    def shutdown(self):

        self.stop_all()

        self.executor.shutdown(
            wait=True
        )

    def create_instance(
        self,
        target: TargetConfig,
        run_config: RunConfig,
        name: str | None = None,
    ):
        if name is None:
            name = self._generate_instance_name()

        self.targets.append(target)
        self.run_config = run_config

        instance = InstanceFactory.create(
            name=name,
            target=target,
            run_config=run_config,
        )

        self._original_totals[name] = (
            run_config.total_requests
        )

        self.add_instance(instance)

        self._checkpoint()

        return instance

    @staticmethod
    def resume(
        state: dict,
        max_workers: int = 3,
        session_store: SessionStore | None = None,
    ) -> "InstanceManager":
        """Rebuild a manager from a persisted
        session so only the remaining requests
        are executed, keeping prior results."""

        run = state.get("run") or {}

        targets = [
            SessionStore.load_target(
                target
            )
            for target in run.get(
                "targets"
            )
            or []
        ]

        original_config = (
            SessionStore.load_run_config(
                run["run_config"]
            )
            if run.get("run_config")
            else None
        )

        manager = InstanceManager(
            max_workers=max_workers,
            session_store=session_store,
            warp=run.get("warp"),
            original_totals=run.get(
                "original_totals"
            )
            or {},
        )

        manager.targets = targets
        manager.run_config = original_config

        for saved in state.get(
            "instances"
        ) or []:

            name = saved["name"]

            prior_results = list(
                saved.get("results") or []
            )

            original_total = (
                manager._original_totals.get(
                    name
                )
                or len(prior_results)
            )

            remaining = max(
                original_total
                - len(prior_results),
                0,
            )

            if remaining == 0:
                # Nothing left to run: keep the
                # instance and its results for
                # statistics only; it is never
                # started again.
                completed_config = RunConfig(
                    total_requests=max(
                        original_total,
                        1,
                    ),

                    page_wait_min=(
                        original_config.page_wait_min
                        if original_config
                        else 0
                    ),
                    page_wait_max=(
                        original_config.page_wait_max
                        if original_config
                        else 0
                    ),
                    request_wait_min=(
                        original_config.request_wait_min
                        if original_config
                        else 0
                    ),
                    request_wait_max=(
                        original_config.request_wait_max
                        if original_config
                        else 0
                    ),
                )

                instance_target = _find_target(
                    targets,
                    saved.get("url"),
                )

                if instance_target is None:
                    instance_target = TargetConfig(
                        url=saved["url"]
                    )

                completed = InstanceFactory.create(
                    name=name,
                    target=instance_target,
                    run_config=completed_config,
                )

                completed.prior_results = (
                    prior_results
                )

                completed.original_total_requests = (
                    original_total
                )

                completed.results = list(
                    prior_results
                )

                completed.runner.results = (
                    completed.results
                )

                completed.status = "completed"

                completed._sync_from_results()

                manager.add_instance(
                    completed
                )

                continue

            if original_config is None:
                continue

            resume_config = RunConfig(
                total_requests=remaining,

                page_wait_min=(
                    original_config.page_wait_min
                ),
                page_wait_max=(
                    original_config.page_wait_max
                ),

                request_wait_min=(
                    original_config.request_wait_min
                ),
                request_wait_max=(
                    original_config.request_wait_max
                ),

                page_timeout_seconds=(
                    original_config.page_timeout_seconds
                ),

                random_page_wait=(
                    original_config.random_page_wait
                ),
                random_request_wait=(
                    original_config.random_request_wait
                ),

                scroll_enabled=(
                    original_config.scroll_enabled
                ),
                scroll_amount=(
                    original_config.scroll_amount
                ),
                scroll_interval=(
                    original_config.scroll_interval
                ),

                show_browser=(
                    original_config.show_browser
                ),
            )

            instance_target = _find_target(
                targets,
                saved.get("url"),
            )

            if instance_target is None:
                instance_target = TargetConfig(
                    url=saved["url"]
                )

            instance = InstanceFactory.create(
                name=name,
                target=instance_target,
                run_config=resume_config,
            )

            instance.prior_results = (
                prior_results
            )

            instance.original_total_requests = (
                original_total
            )

            instance.results = list(
                prior_results
            )

            instance.runner.results = (
                instance.results
            )

            instance._sync_from_results()

            manager.add_instance(instance)

        return manager

    def _generate_instance_name(self) -> str:
        index = 1

        while f"instance-{index}" in self.instances:
            index += 1

        return f"instance-{index}"