import re
import threading

import customtkinter as ctk
from tkinter import messagebox
from pathlib import Path

from core.manager import InstanceManager
from core.models import ProxyConfig, RunConfig, TargetConfig
from core.session import SessionStore


# Log line colors (dark theme)
LOG_TAG_COLORS = {
    "success": "#7CB342",
    "error": "#E5484D",
    "warning": "#E0A82E",
    "header": "#8A8A8A",
}

# Instance status colors
STATUS_COLORS = {
    "running": "#4A9EDE",
    "completed": "#7CB342",
    "failed": "#E5484D",
    "stopped": "#E0A82E",
    "idle": "#9E9E9E",
}

LOG_LEVEL_PATTERN = re.compile(
    r"^\[.*?\] \[.*?\] (INFO|WARNING|ERROR): "
)


class TargetRow:
    def __init__(self, parent, index, remove_callback):
        self.index = index
        self.remove_callback = remove_callback

        self.frame = ctk.CTkFrame(parent)
        self.frame.pack(fill="x", padx=8, pady=6)

        self.frame.grid_columnconfigure(1, weight=1)
        self.frame.grid_columnconfigure(4, weight=1)

        ctk.CTkLabel(
            self.frame, text=f"Target {index}", width=70
        ).grid(row=0, column=0, padx=6, pady=6)

        self.url_entry = ctk.CTkEntry(
            self.frame, placeholder_text="https://example.com"
        )
        self.url_entry.grid(
            row=0, column=1, columnspan=3,
            padx=6, pady=6, sticky="ew"
        )

        self.proxy_enabled = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(
            self.frame,
            text="Proxy",
            variable=self.proxy_enabled,
            command=self._toggle_proxy,
        ).grid(row=0, column=4, padx=6, pady=6, sticky="w")

        self.remove_button = ctk.CTkButton(
            self.frame,
            text="Remove",
            width=75,
            command=lambda: remove_callback(self),
        )
        self.remove_button.grid(row=0, column=5, padx=6, pady=6)

        self.proxy_type = ctk.CTkOptionMenu(
            self.frame,
            values=["socks5", "http", "https"],
            width=100,
            state="disabled",
        )
        self.proxy_type.set("socks5")
        self.proxy_type.grid(row=1, column=0, padx=6, pady=6)

        self.proxy_host = ctk.CTkEntry(
            self.frame, placeholder_text="127.0.0.1", state="disabled"
        )
        self.proxy_host.grid(
            row=1, column=1, padx=6, pady=6, sticky="ew"
        )

        self.proxy_port = ctk.CTkEntry(
            self.frame, placeholder_text="10808", state="disabled", width=90
        )
        self.proxy_port.grid(row=1, column=2, padx=6, pady=6)

        self.proxy_username = ctk.CTkEntry(
            self.frame, placeholder_text="Username", state="disabled"
        )
        self.proxy_username.grid(
            row=1, column=3, padx=6, pady=6, sticky="ew"
        )

        self.proxy_password = ctk.CTkEntry(
            self.frame, placeholder_text="Password",
            state="disabled", show="*"
        )
        self.proxy_password.grid(
            row=1, column=4, padx=6, pady=6, sticky="ew"
        )

    def _toggle_proxy(self):
        state = "normal" if self.proxy_enabled.get() else "disabled"
        for widget in (
            self.proxy_type,
            self.proxy_host,
            self.proxy_port,
            self.proxy_username,
            self.proxy_password,
        ):
            widget.configure(state=state)

    def get_target(self):
        url = self.url_entry.get().strip()

        if not url:
            raise ValueError(f"Target {self.index}: URL cannot be empty.")

        if not (url.startswith("http://") or url.startswith("https://")):
            raise ValueError(
                f"Target {self.index}: URL must start with http:// or https://."
            )

        if not self.proxy_enabled.get():
            return TargetConfig(url=url)

        host = self.proxy_host.get().strip()
        port_text = self.proxy_port.get().strip()

        if not host:
            raise ValueError(
                f"Target {self.index}: proxy host is required."
            )

        try:
            port = int(port_text)
        except ValueError as exc:
            raise ValueError(
                f"Target {self.index}: proxy port must be an integer."
            ) from exc

        proxy = ProxyConfig(
            type=self.proxy_type.get(),
            host=host,
            port=port,
            username=self.proxy_username.get().strip() or None,
            password=self.proxy_password.get().strip() or None,
        )
        return TargetConfig(url=url, proxy=proxy)

    def destroy(self):
        self.frame.destroy()


class RequestRunnerGUI(ctk.CTk):
    def __init__(self):
        super().__init__()

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")

        self.title("URL Request Sender")
        self.geometry("1280x820")
        self.minsize(1080, 700)

        self.manager = None
        self.target_rows = []
        self.running = False
        self.monitor_job = None

        self.session_store = SessionStore()

        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=2)

        self._build_header()
        self._build_settings()
        self._build_targets()
        self._build_controls()
        self._build_instances()
        self._build_log()

        self.add_target()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._restore_session()

    def _build_header(self):
        frame = ctk.CTkFrame(self, corner_radius=10)
        frame.grid(
            row=0, column=0, columnspan=2,
            padx=16, pady=(16, 8), sticky="ew"
        )
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame,
            text="URL Request Sender",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, padx=14, pady=(12, 4), sticky="w")

        ctk.CTkLabel(
            frame,
            text="Configure targets, then press START ALL.",
        ).grid(row=1, column=0, padx=14, pady=(0, 12), sticky="w")

    def _build_settings(self):
        frame = ctk.CTkFrame(self, corner_radius=10)
        frame.grid(row=1, column=0, padx=(16, 8), pady=8, sticky="nsew")

        for col in range(2):
            frame.grid_columnconfigure(col, weight=1)

        fields = [
            ("Requests", "10"),
            ("Page wait min", "3"),
            ("Page wait max", "8"),
            ("Request wait min", "2"),
            ("Request wait max", "5"),
            ("Page timeout (sec)", "30"),
            ("Scroll amount (px)", "500"),
            ("Scroll interval (sec)", "1"),
        ]

        self.settings_entries = []
        self.setting_fields = []

        for label, default in fields:
            label_widget = ctk.CTkLabel(frame, text=label)

            entry = ctk.CTkEntry(frame)
            entry.insert(0, default)

            self.setting_fields.append((label_widget, entry))
            self.settings_entries.append(entry)

        self.random_checkbox = ctk.CTkCheckBox(
            frame,
            text="Random",
            command=self._toggle_random_waits,
        )
        self.random_checkbox.select()

        self.scroll_enabled = ctk.BooleanVar(value=False)
        self.scroll_checkbox = ctk.CTkCheckBox(
            frame,
            text="Scroll during page wait",
            variable=self.scroll_enabled,
            command=self._layout_settings_fields,
        )

        # Ticked (default): every request opens a
        # visible browser window. Unticked: the
        # requests run in the background headless.
        self.show_browser = ctk.BooleanVar(value=True)
        self.show_browser_checkbox = ctk.CTkCheckBox(
            frame,
            text="Show browser window",
            variable=self.show_browser,
        )

        self.warp_enabled = ctk.BooleanVar(value=False)
        self.warp_checkbox = ctk.CTkCheckBox(
            frame,
            text="Use WARP local proxy",
            variable=self.warp_enabled,
            command=self._toggle_warp_proxy,
        )

        self.warp_proxy_type_label = ctk.CTkLabel(
            frame, text="WARP proxy type"
        )

        self.warp_proxy_type = ctk.CTkOptionMenu(
            frame,
            values=["socks5", "https"],
            width=100,
            state="disabled",
        )
        self.warp_proxy_type.set("socks5")

        self.warp_proxy_port_label = ctk.CTkLabel(
            frame, text="WARP proxy port"
        )

        self.warp_proxy_port = ctk.CTkEntry(
            frame,
            placeholder_text="Port configured in WARP",
            state="disabled",
        )

        self._layout_settings_fields()

    def _toggle_random_waits(self):
        self._layout_settings_fields()

    def _layout_settings_fields(self):
        random_enabled = self.random_checkbox.get() == 1
        scroll_enabled = self.scroll_enabled.get() == 1

        # Base fields: requests, page wait,
        # request wait, page timeout. Min/max
        # wait fields (2, 4) only show with
        # random enabled; scroll fields (6, 7)
        # only show with scrolling enabled.
        visible_fields = [0, 1, 3, 5]

        if random_enabled:
            visible_fields += [2, 4]

        if scroll_enabled:
            visible_fields += [6, 7]

        visible_fields.sort()

        labels = {
            0: "Requests",
            1: "Page wait min" if random_enabled else "Page wait",
            2: "Page wait max",
            3: "Request wait min" if random_enabled else "Request wait",
            4: "Request wait max",
            5: "Page timeout (sec)",
            6: "Scroll amount (px)",
            7: "Scroll interval (sec)",
        }

        for label_widget, entry in self.setting_fields:
            label_widget.grid_forget()
            entry.grid_forget()

        for slot, index in enumerate(visible_fields):
            row = (slot // 2) * 2
            col = slot % 2
            label_widget, entry = self.setting_fields[index]

            label_widget.configure(text=labels[index])
            label_widget.grid(
                row=row, column=col,
                padx=8, pady=(10, 4), sticky="w"
            )
            entry.grid(
                row=row + 1, column=col,
                padx=8, pady=(0, 10), sticky="ew"
            )

        controls_row = (len(visible_fields) // 2) * 2

        self.random_checkbox.grid_forget()
        self.scroll_checkbox.grid_forget()
        self.show_browser_checkbox.grid_forget()
        self.warp_checkbox.grid_forget()
        self.warp_proxy_type_label.grid_forget()
        self.warp_proxy_type.grid_forget()
        self.warp_proxy_port_label.grid_forget()
        self.warp_proxy_port.grid_forget()

        self.random_checkbox.grid(
            row=controls_row, column=0, columnspan=2,
            padx=8, pady=(0, 10), sticky="w"
        )
        self.scroll_checkbox.grid(
            row=controls_row + 1, column=0, columnspan=2,
            padx=8, pady=(0, 10), sticky="w"
        )
        self.show_browser_checkbox.grid(
            row=controls_row + 2, column=0, columnspan=2,
            padx=8, pady=(0, 10), sticky="w"
        )
        self.warp_checkbox.grid(
            row=controls_row + 3, column=0, columnspan=2,
            padx=8, pady=(0, 10), sticky="w"
        )
        self.warp_proxy_type_label.grid(
            row=controls_row + 4, column=0,
            padx=8, pady=(0, 4), sticky="w"
        )
        self.warp_proxy_port_label.grid(
            row=controls_row + 4, column=1,
            padx=8, pady=(0, 4), sticky="w"
        )
        self.warp_proxy_type.grid(
            row=controls_row + 5, column=0,
            padx=8, pady=(0, 10), sticky="ew"
        )
        self.warp_proxy_port.grid(
            row=controls_row + 5, column=1,
            padx=8, pady=(0, 10), sticky="ew"
        )

    def _toggle_warp_proxy(self):
        state = "normal" if self.warp_enabled.get() else "disabled"
        self.warp_proxy_type.configure(state=state)
        self.warp_proxy_port.configure(state=state)

    def _build_targets(self):
        outer = ctk.CTkFrame(self, corner_radius=10)
        outer.grid(row=1, column=1, padx=(8, 16), pady=8, sticky="nsew")
        outer.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(outer, fg_color="transparent")
        header.grid(row=0, column=0, padx=8, pady=8, sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Targets",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        self.add_target_button = ctk.CTkButton(
            header,
            text="+ Add URL",
            width=100,
            command=self.add_target,
        )
        self.add_target_button.grid(row=0, column=1, sticky="e")

        self.targets_container = ctk.CTkFrame(outer, fg_color="transparent")
        self.targets_container.grid(
            row=1, column=0, padx=8, pady=(0, 8), sticky="ew"
        )

    def _build_controls(self):
        frame = ctk.CTkFrame(self, corner_radius=10)
        frame.grid(row=2, column=0, columnspan=2, padx=16, pady=8, sticky="ew")

        for col in range(3):
            frame.grid_columnconfigure(col, weight=1)

        self.start_button = ctk.CTkButton(
            frame,
            text="START ALL",
            height=42,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self.start_all,
        )
        self.start_button.grid(row=0, column=0, padx=8, pady=10, sticky="ew")

        self.stop_button = ctk.CTkButton(
            frame,
            text="STOP ALL",
            height=42,
            fg_color="#C53030",
            hover_color="#9B2C2C",
            command=self.stop_all,
            state="disabled",
        )
        self.stop_button.grid(row=0, column=1, padx=8, pady=10, sticky="ew")

        ctk.CTkButton(
            frame,
            text="CLEAR LOG",
            height=42,
            command=self.clear_log,
        ).grid(row=0, column=2, padx=8, pady=10, sticky="ew")

    def _build_instances(self):
        frame = ctk.CTkFrame(self, corner_radius=10)
        frame.grid(row=3, column=0, columnspan=2, padx=16, pady=8, sticky="ew")
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame,
            text="Instances",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, padx=12, pady=(10, 6), sticky="w")

        self.instances_container = ctk.CTkFrame(
            frame, fg_color="transparent"
        )
        self.instances_container.grid(
            row=1, column=0, padx=12, pady=(0, 10), sticky="ew"
        )
        self.instances_container.grid_columnconfigure(
            0, weight=1
        )

        self.instance_labels: dict[str, ctk.CTkLabel] = {}

        self.placeholder_label = ctk.CTkLabel(
            self.instances_container,
            text="No instances created.",
            justify="left",
            text_color=STATUS_COLORS["idle"],
        )
        self.placeholder_label.grid(
            row=0, column=0, padx=4, pady=2, sticky="w"
        )

    def _update_instance_labels(self, lines_by_status):
        """Rebuild the per-instance status lines,
        each colored by its status."""

        for label in self.instance_labels.values():
            label.destroy()

        self.instance_labels.clear()

        if not lines_by_status:
            self.placeholder_label.grid()
            return

        self.placeholder_label.grid_forget()

        for row, (name, text, status) in enumerate(lines_by_status):
            label = ctk.CTkLabel(
                self.instances_container,
                text=text,
                justify="left",
                text_color=STATUS_COLORS.get(
                    status, STATUS_COLORS["idle"]
                ),
            )
            label.grid(
                row=row, column=0,
                padx=4, pady=2, sticky="w"
            )
            self.instance_labels[name] = label

    def _build_log(self):
        frame = ctk.CTkFrame(self, corner_radius=10)
        frame.grid(
            row=4, column=0, columnspan=2,
            padx=16, pady=(8, 16), sticky="ew"
        )
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame,
            text="Execution log",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, padx=12, pady=(10, 6), sticky="w")

        self.log_box = ctk.CTkTextbox(
            frame, height=180, state="disabled", wrap="word"
        )
        self.log_box.grid(
            row=1, column=0, padx=12, pady=(0, 12), sticky="ew"
        )

        # Color tags for log lines
        for tag, color in LOG_TAG_COLORS.items():
            self.log_box.tag_config(tag, foreground=color)

    @staticmethod
    def _tag_for_line(line: str) -> str | None:
        if line.startswith("===== "):
            return "header"

        match = LOG_LEVEL_PATTERN.match(line)

        if match is None:
            return None

        level = match.group(1)

        if level == "ERROR":
            return "error"

        if level == "WARNING":
            return "warning"

        # Successful request completion lines
        if "completed → status=" in line:
            return "success"

        return None

    def add_target(self):
        row = TargetRow(
            self.targets_container,
            len(self.target_rows) + 1,
            self.remove_target,
        )
        self.target_rows.append(row)

    def remove_target(self, row):
        if self.running:
            return

        if len(self.target_rows) <= 1:
            messagebox.showinfo(
                "Target",
                "At least one target is required.",
            )
            return

        row.destroy()
        self.target_rows.remove(row)

        for index, target_row in enumerate(self.target_rows, start=1):
            target_row.index = index

    def _create_run_config(self):
        random_wait = self.random_checkbox.get() == 1

        try:
            total_requests = int(self.settings_entries[0].get().strip())
            page_min = float(self.settings_entries[1].get().strip())
            request_min = float(self.settings_entries[3].get().strip())
            page_timeout = float(self.settings_entries[5].get().strip())
        except ValueError as exc:
            raise ValueError(
                "Requests and wait values must be numeric."
            ) from exc

        if random_wait:
            try:
                page_max = float(self.settings_entries[2].get().strip())
                request_max = float(self.settings_entries[4].get().strip())
            except ValueError as exc:
                raise ValueError(
                    "Requests and wait values must be numeric."
                ) from exc

        else:
            # The max fields are hidden without
            # Random and their values are unused:
            # mirror the min values so stale
            # hidden entries can never fail
            # validation.
            page_max = page_min
            request_max = request_min

        scroll_enabled = self.scroll_enabled.get() == 1

        scroll_amount = 500.0
        scroll_interval = 1.0

        if scroll_enabled:
            try:
                scroll_amount = float(self.settings_entries[6].get().strip())
                scroll_interval = float(self.settings_entries[7].get().strip())
            except ValueError as exc:
                raise ValueError(
                    "Scroll amount and interval must be numeric."
                ) from exc

        return RunConfig(
            total_requests=total_requests,
            page_wait_min=page_min,
            page_wait_max=page_max,
            request_wait_min=request_min,
            request_wait_max=request_max,
            page_timeout_seconds=page_timeout,
            random_page_wait=random_wait,
            random_request_wait=random_wait,
            scroll_enabled=scroll_enabled,
            scroll_amount=scroll_amount,
            scroll_interval=scroll_interval,
            show_browser=self.show_browser.get() == 1,
        )

    def _create_targets(self):
        return [row.get_target() for row in self.target_rows]

    def _get_warp_proxy(self):
        if not self.warp_enabled.get():
            return None

        port_text = self.warp_proxy_port.get().strip()

        try:
            port = int(port_text)
        except ValueError as exc:
            raise ValueError(
                "WARP local proxy requires the port configured in WARP."
            ) from exc

        return ProxyConfig(
            type=self.warp_proxy_type.get(),
            host="127.0.0.1",
            port=port,
        )

    def _restore_session(self):
        """Load the persisted session on startup:
        restore the GUI config, and offer to
        resume an interrupted run."""

        state = self.session_store.load()

        if state is None:
            return

        if SessionStore.is_interrupted(state):
            summary = self._session_summary(state)

            resume = messagebox.askyesno(
                "Interrupted run found",
                f"An interrupted run was found:\n\n"
                f"{summary}\n\n"
                f"Resume the remaining requests?",
            )

            if resume:
                self._apply_session(state)
                self._resume_session(state)
                return

            self.session_store.clear()

        self._apply_session(state)

    @staticmethod
    def _session_summary(state: dict) -> str:
        lines = []

        for instance in state.get(
            "instances"
        ) or []:
            results = instance.get(
                "results"
            ) or []

            original_totals = (
                state.get("run") or {}
            ).get("original_totals") or {}

            total = original_totals.get(
                instance["name"]
            ) or len(results)

            lines.append(
                f"{instance['name']}"
                f" | {instance.get('url', '?')}"
                f" | {len(results)}/{total} requests"
            )

        return "\n".join(lines)

    def _apply_session(self, state: dict):
        """Restore settings fields and target
        rows from a persisted session."""

        run = state.get("run") or {}

        run_config = run.get("run_config")

        if run_config:
            try:
                self.settings_entries[
                    0
                ].delete(0, "end")
                self.settings_entries[
                    0
                ].insert(
                    0,
                    str(
                        run_config[
                            "total_requests"
                        ]
                    ),
                )

                defaults = [
                    "3", "8", "2", "5", "30",
                ]

                wait_values = [
                    run_config.get(
                        "page_wait_min"
                    ),
                    run_config.get(
                        "page_wait_max"
                    ),
                    run_config.get(
                        "request_wait_min"
                    ),
                    run_config.get(
                        "request_wait_max"
                    ),
                    run_config.get(
                        "page_timeout_seconds"
                    ),
                ]

                for entry, value, default in zip(
                    self.settings_entries[1:6],
                    wait_values,
                    defaults,
                ):
                    entry.delete(0, "end")
                    entry.insert(
                        0,
                        str(
                            value
                            if value is not None
                            else default
                        ),
                    )

                scroll_values = [
                    run_config.get(
                        "scroll_amount"
                    ),
                    run_config.get(
                        "scroll_interval"
                    ),
                ]

                scroll_defaults = [
                    "500", "1",
                ]

                for entry, value, default in zip(
                    self.settings_entries[6:8],
                    scroll_values,
                    scroll_defaults,
                ):
                    entry.delete(0, "end")
                    entry.insert(
                        0,
                        str(
                            value
                            if value is not None
                            else default
                        ),
                    )

                random_wait = run_config.get(
                    "random_page_wait"
                )

                if random_wait is None:
                    random_wait = True

                if random_wait:
                    self.random_checkbox.select()
                else:
                    self.random_checkbox.deselect()

                if run_config.get(
                    "scroll_enabled"
                ):
                    self.scroll_checkbox.select()
                else:
                    self.scroll_checkbox.deselect()

                # Old sessions predate the toggle:
                # default to the visible window, the
                # behavior they were created with.
                if run_config.get(
                    "show_browser", True
                ):
                    self.show_browser_checkbox.select()
                else:
                    self.show_browser_checkbox.deselect()

                self._layout_settings_fields()

            except (KeyError, TypeError):
                pass

        warp = run.get("warp")

        if warp and warp.get("enabled"):
            self.warp_enabled.set(True)

            self.warp_proxy_type.set(
                warp.get("type", "socks5")
            )

            self.warp_proxy_port.delete(
                0,
                "end",
            )
            self.warp_proxy_port.insert(
                0,
                str(warp.get("port", "")),
            )

            self._toggle_warp_proxy()

        targets = run.get("targets") or []

        if targets:
            for row in list(
                self.target_rows
            ):
                row.destroy()

            self.target_rows = []

            for target in targets:
                self._add_target_row(
                    target
                )

    def _add_target_row(self, target: dict):
        """Append a target row pre-populated
        from a persisted target dict."""

        self.add_target()

        row = self.target_rows[-1]

        url = target.get("url", "")

        if url:
            row.url_entry.delete(0, "end")
            row.url_entry.insert(0, url)

        proxy = target.get("proxy")

        if proxy:
            row.proxy_enabled.set(True)

            row.proxy_type.set(
                proxy.get(
                    "type", "socks5"
                )
            )

            row.proxy_host.delete(0, "end")
            row.proxy_host.insert(
                0,
                proxy.get("host", ""),
            )

            row.proxy_port.delete(0, "end")
            row.proxy_port.insert(
                0,
                str(proxy.get("port", "")),
            )

            if proxy.get("username"):
                row.proxy_username.delete(
                    0,
                    "end",
                )
                row.proxy_username.insert(
                    0,
                    proxy["username"],
                )

            if proxy.get("password"):
                row.proxy_password.delete(
                    0,
                    "end",
                )
                row.proxy_password.insert(
                    0,
                    proxy["password"],
                )

            row._toggle_proxy()

    def _resume_session(self, state: dict):
        """Rebuild the interrupted run and
        start only the remaining requests."""

        try:
            self.manager = (
                InstanceManager.resume(
                    state,
                    max_workers=max(
                        1,
                        len(
                            state.get(
                                "instances"
                            )
                            or []
                        ),
                    ),
                    session_store=(
                        self.session_store
                    ),
                )
            )
        except Exception as error:
            messagebox.showerror(
                "Resume failed",
                f"Could not resume the session: {error}",
            )

            self.session_store.clear()
            return

        instances = (
            self.manager.list_instances()
        )

        if not instances:
            messagebox.showinfo(
                "Resume",
                "Nothing left to resume.",
            )

            self.session_store.clear()
            return

        self.running = True
        self.start_button.configure(
            state="disabled"
        )
        self.stop_button.configure(
            state="normal"
        )
        self.add_target_button.configure(
            state="disabled"
        )

        for row in self.target_rows:
            row.remove_button.configure(
                state="disabled"
            )

        # Keep the old log content on
        # resume: only fresh runs clear it.
        self.log(
            f"Resumed {len(instances)} "
            f"instance(s) with remaining "
            f"requests."
        )

        try:
            self.manager.start_all()
            self.log(
                "Remaining requests started."
            )
        except Exception as error:
            self.log(f"Resume error: {error}")

        self._schedule_monitor()

    def start_all(self):
        if self.running:
            return

        try:
            run_config = self._create_run_config()
            targets = self._create_targets()
            warp_proxy = self._get_warp_proxy()

            if warp_proxy is not None:
                if any(target.proxy is not None for target in targets):
                    raise ValueError(
                        "Disable target-specific proxies before using WARP "
                        "local proxy."
                    )

                targets = [
                    TargetConfig(url=target.url, proxy=warp_proxy)
                    for target in targets
                ]

            warp_info = None

            if warp_proxy is not None:
                warp_info = {
                    "enabled": True,
                    "type": warp_proxy.type,
                    "port": warp_proxy.port,
                }

            self.manager = InstanceManager(
                max_workers=max(1, len(targets)),
                session_store=self.session_store,
                warp=warp_info,
            )
            instances = self.manager.create_from_targets(
                targets=targets,
                run_config=run_config,
            )
        except (ValueError, TypeError) as error:
            messagebox.showerror(
                "Configuration error",
                str(error),
            )
            return
        except Exception as error:
            messagebox.showerror(
                "Startup error",
                str(error),
            )
            return

        self.running = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.add_target_button.configure(state="disabled")

        for row in self.target_rows:
            row.remove_button.configure(state="disabled")

        # Start each GUI run with clean per-instance log files.
        for instance in instances:
            try:
                instance.runner.logger.clear()
            except Exception:
                pass

        self.clear_log()
        self.log(f"Created {len(instances)} instance(s).")

        try:
            self.manager.start_all()
            self.log("All instances started.")
        except Exception as error:
            self.log(f"Start error: {error}")

        self._schedule_monitor()

    def stop_all(self):
        if not self.manager or not self.running:
            return

        self.stop_button.configure(state="disabled")
        self.log("Stopping all instances...")

        threading.Thread(
            target=self._stop_all_worker,
            daemon=True,
        ).start()

    def _stop_all_worker(self):
        try:
            self.manager.stop_all()
            self.after(0, lambda: self.log("Stop request completed."))
        except Exception as error:
            self.after(0, lambda: self.log(f"Stop error: {error}"))

    def _schedule_monitor(self):
        if self.monitor_job is not None:
            self.after_cancel(self.monitor_job)

        self.monitor_job = self.after(300, self._monitor_instances)

    def _monitor_instances(self):
        if not self.manager:
            return

        instances = self.manager.list_instances()
        lines_by_status = []
        all_finished = True

        for instance in instances:
            # BrowserRunner updates its results list live while requests run.
            results = getattr(instance.runner, "results", None)

            if results is None:
                results = instance.results

            executed = len(results)

            successful = sum(
                1
                for result in results
                if result.get("success") is True
            )

            failed = sum(
                1
                for result in results
                if result.get("success") is False
            )

            requested = instance.original_total_requests
            remaining = max(requested - executed, 0)

            text = (
                f"{instance.config.name}"
                f" | {instance.status.upper()}"
                f" | {executed}/{requested}"
                f" | success={successful}"
                f" | failed={failed}"
                f" | remaining={remaining}"
            )

            lines_by_status.append(
                (instance.config.name, text, instance.status)
            )

            if instance.status == "running":
                all_finished = False

        self._update_instance_labels(lines_by_status)

        self.refresh_logs()

        if all_finished:
            # Persist the terminal statuses so
            # the next launch restores settings
            # instead of offering resume.
            try:
                self.manager.save_session()
            except Exception:
                pass

            self._execution_finished()
            return

        self.monitor_job = self.after(
            500,
            self._monitor_instances,
        )

    def _execution_finished(self):
        self.running = False
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.add_target_button.configure(state="normal")

        for row in self.target_rows:
            row.remove_button.configure(state="normal")

        self.log("Execution finished.")

    def refresh_logs(self):
        if not self.manager:
            return

        all_logs = []

        for instance in self.manager.list_instances():
            log_file = (
                Path("logs")
                / f"{instance.config.name}.log"
            )

            if not log_file.exists():
                continue

            try:
                content = log_file.read_text(
                    encoding="utf-8"
                ).strip()

                if content:
                    all_logs.append(
                        f"===== {log_file.name} ====="
                    )
                    all_logs.extend(
                        content.splitlines()
                    )

            except OSError as error:
                all_logs.append(
                    f"===== {log_file.name} ====="
                )
                all_logs.append(
                    f"Error reading log: {error}"
                )

        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")

        for line in all_logs:
            tag = self._tag_for_line(line)
            self.log_box.insert("end", line + "\n", tag)

        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def log(self, message):
        self.after(0, self._append_log, message)

    def _append_log(self, message):
        self.log_box.configure(state="normal")
        self.log_box.insert(
            "end", message + "\n", self._tag_for_line(message)
        )
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _on_close(self):
        if self.manager:
            try:
                self.manager.shutdown()
            except Exception:
                pass
        self.destroy()


def main():
    app = RequestRunnerGUI()
    app.mainloop()


if __name__ == "__main__":
    main()
