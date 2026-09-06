
import threading

import customtkinter as ctk
from tkinter import messagebox
from pathlib import Path

from core.manager import InstanceManager
from core.models import ProxyConfig, RunConfig, TargetConfig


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

        visible_fields = [0, 1, 3, 5]

        if random_enabled:
            visible_fields = [0, 1, 2, 3, 4, 5]

        labels = {
            0: "Requests",
            1: "Page wait min" if random_enabled else "Page wait",
            2: "Page wait max",
            3: "Request wait min" if random_enabled else "Request wait",
            4: "Request wait max",
            5: "Page timeout (sec)",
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
        self.warp_checkbox.grid_forget()
        self.warp_proxy_type_label.grid_forget()
        self.warp_proxy_type.grid_forget()
        self.warp_proxy_port_label.grid_forget()
        self.warp_proxy_port.grid_forget()

        self.random_checkbox.grid(
            row=controls_row, column=0, columnspan=2,
            padx=8, pady=(0, 10), sticky="w"
        )
        self.warp_checkbox.grid(
            row=controls_row + 1, column=0, columnspan=2,
            padx=8, pady=(0, 10), sticky="w"
        )
        self.warp_proxy_type_label.grid(
            row=controls_row + 2, column=0,
            padx=8, pady=(0, 4), sticky="w"
        )
        self.warp_proxy_port_label.grid(
            row=controls_row + 2, column=1,
            padx=8, pady=(0, 4), sticky="w"
        )
        self.warp_proxy_type.grid(
            row=controls_row + 3, column=0,
            padx=8, pady=(0, 10), sticky="ew"
        )
        self.warp_proxy_port.grid(
            row=controls_row + 3, column=1,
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

        ctk.CTkLabel(
            frame,
            text="Instances",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(10, 6))

        self.instances_label = ctk.CTkLabel(
            frame,
            text="No instances created.",
            justify="left",
        )
        self.instances_label.pack(anchor="w", padx=12, pady=(0, 10))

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
        try:
            total_requests = int(self.settings_entries[0].get().strip())
            page_min = float(self.settings_entries[1].get().strip())
            page_max = float(self.settings_entries[2].get().strip())
            request_min = float(self.settings_entries[3].get().strip())
            request_max = float(self.settings_entries[4].get().strip())
            page_timeout = float(self.settings_entries[5].get().strip())
        except ValueError as exc:
            raise ValueError(
                "Requests and wait values must be numeric."
            ) from exc

        random_wait = self.random_checkbox.get() == 1

        return RunConfig(
            total_requests=total_requests,
            page_wait_min=page_min,
            page_wait_max=page_max,
            request_wait_min=request_min,
            request_wait_max=request_max,
            page_timeout_seconds=page_timeout,
            random_page_wait=random_wait,
            random_request_wait=random_wait,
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

            self.manager = InstanceManager(
                max_workers=max(1, len(targets))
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
        lines = []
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

            requested = instance.config.total_requests
            remaining = max(requested - executed, 0)

            lines.append(
                f"{instance.config.name}"
                f" | {instance.status.upper()}"
                f" | {executed}/{requested}"
                f" | success={successful}"
                f" | failed={failed}"
                f" | remaining={remaining}"
            )

            if instance.status == "running":
                all_finished = False

        self.instances_label.configure(
            text="\n".join(lines) if lines else "No instances created."
        )

        self.refresh_logs()

        if all_finished:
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
                        f"===== {log_file.name} =====\n"
                        f"{content}"
                    )

            except OSError as error:
                all_logs.append(
                    f"===== {log_file.name} =====\n"
                    f"Error reading log: {error}"
                )

        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")

        if all_logs:
            self.log_box.insert(
                "1.0",
                "\n\n".join(all_logs)
            )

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
        self.log_box.insert("end", message + "\n")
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
