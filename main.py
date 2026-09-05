import os
import random
import subprocess
import sys
import threading
import time
from tkinter import filedialog, messagebox
import customtkinter as ctk
from playwright.sync_api import sync_playwright, Error as PlaywrightError

# Configure initial appearance and default theme
ctk.set_appearance_mode("Dark")  # Options: "System", "Dark", "Light"
ctk.set_default_color_theme("blue")


class HeadlessBrowserApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Headless Browser Request Runner (Ryan)")
        self.geometry("700 x 740")
        self.minsize(620, 620)

        # Thread cancellation flag
        self.stop_requested = threading.Event()

        # Request Counters
        self.success_count = 0
        self.error_count = 0
        self.completed_count = 0
        self.total_target = 0

        # UI Layout Grid
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        # 1. Header & Theme Toggle Frame
        header_frame = ctk.CTkFrame(self, corner_radius=10)
        header_frame.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="ew")
        header_frame.grid_columnconfigure(0, weight=1)

        title_label = ctk.CTkLabel(
            header_frame,
            text="Headless Request Dispatcher (Ryan)",
            font=ctk.CTkFont(size=18, weight="bold")
        )
        title_label.grid(row=0, column=0, padx=15, pady=10, sticky="w")

        self.theme_switch = ctk.CTkSwitch(
            header_frame,
            text="Dark Mode",
            command=self.toggle_theme
        )
        self.theme_switch.select()
        self.theme_switch.grid(row=0, column=1, padx=15, pady=10, sticky="e")

        # 2. Input Configuration Frame
        input_frame = ctk.CTkFrame(self, corner_radius=10)
        input_frame.grid(row=1, column=0, padx=20, pady=10, sticky="ew")
        input_frame.grid_columnconfigure((1, 2, 3), weight=1)

        # URL Input (Defaults to google.com)
        url_label = ctk.CTkLabel(input_frame, text="Target URL:")
        url_label.grid(row=0, column=0, padx=15, pady=(15, 8), sticky="w")

        self.url_entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="https://google.com"
        )
        self.url_entry.insert(0, "https://google.com")
        self.url_entry.grid(row=0, column=1, columnspan=3, padx=15, pady=(15, 8), sticky="ew")

        # Fixed Duration/Timeout Input
        self.time_label = ctk.CTkLabel(input_frame, text="Fixed Stay Open:")
        self.time_label.grid(row=1, column=0, padx=15, pady=8, sticky="w")

        self.time_entry = ctk.CTkEntry(input_frame, placeholder_text="5", width=100)
        self.time_entry.insert(0, "5")
        self.time_entry.grid(row=1, column=1, padx=(15, 8), pady=8, sticky="w")

        self.unit_menu = ctk.CTkOptionMenu(
            input_frame,
            values=["Seconds", "Minutes"],
            width=110
        )
        self.unit_menu.set("Seconds")
        self.unit_menu.grid(row=1, column=2, padx=(0, 15), pady=8, sticky="w")

        # Randomize Checkbox
        self.random_checkbox = ctk.CTkCheckBox(
            input_frame,
            text="Randomize Wait Time",
            command=self.toggle_random_mode,
            font=ctk.CTkFont(weight="bold")
        )
        self.random_checkbox.grid(row=2, column=0, columnspan=2, padx=15, pady=8, sticky="w")

        # Random Range Inputs (Min - Max)
        range_box_frame = ctk.CTkFrame(input_frame, fg_color="transparent")
        range_box_frame.grid(row=2, column=2, columnspan=2, padx=15, pady=8, sticky="w")

        min_label = ctk.CTkLabel(range_box_frame, text="Min:")
        min_label.pack(side="left", padx=(0, 4))

        self.min_entry = ctk.CTkEntry(range_box_frame, placeholder_text="3", width=65, state="disabled")
        self.min_entry.insert(0, "3")
        self.min_entry.pack(side="left", padx=(0, 8))

        max_label = ctk.CTkLabel(range_box_frame, text="Max:")
        max_label.pack(side="left", padx=(0, 4))

        self.max_entry = ctk.CTkEntry(range_box_frame, placeholder_text="10", width=65, state="disabled")
        self.max_entry.insert(0, "10")
        self.max_entry.pack(side="left", padx=(0, 0))

        # Request Count Input (N requests)
        count_label = ctk.CTkLabel(input_frame, text="Total Requests (N):")
        count_label.grid(row=3, column=0, padx=15, pady=(8, 15), sticky="w")

        self.count_entry = ctk.CTkEntry(input_frame, placeholder_text="1", width=100)
        self.count_entry.insert(0, "1")
        self.count_entry.grid(row=3, column=1, padx=(15, 8), pady=(8, 15), sticky="w")

        # 3. Action Buttons Frame
        button_frame = ctk.CTkFrame(self, fg_color="transparent")
        button_frame.grid(row=2, column=0, padx=20, pady=10, sticky="ew")
        button_frame.grid_columnconfigure(0, weight=3)
        button_frame.grid_columnconfigure(1, weight=2)
        button_frame.grid_columnconfigure(2, weight=2)

        self.run_btn = ctk.CTkButton(
            button_frame,
            text="Launch Requests",
            command=self.start_worker_thread,
            font=ctk.CTkFont(weight="bold")
        )
        self.run_btn.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        self.stop_btn = ctk.CTkButton(
            button_frame,
            text="Stop",
            command=self.stop_worker,
            state="disabled",
            fg_color="#E53E3E",
            hover_color="#C53030"
        )
        self.stop_btn.grid(row=0, column=1, padx=(0, 8), sticky="ew")

        self.install_btn = ctk.CTkButton(
            button_frame,
            text="Reinstall Browser",
            command=self.start_install_thread,
            fg_color="#4A5568",
            hover_color="#2D3748"
        )
        self.install_btn.grid(row=0, column=2, sticky="ew")

        # 4. Status Counter Card Frame
        stats_frame = ctk.CTkFrame(self, corner_radius=10)
        stats_frame.grid(row=3, column=0, padx=20, pady=5, sticky="ew")
        stats_frame.grid_columnconfigure((0, 1, 2), weight=1)

        self.progress_stat_label = ctk.CTkLabel(
            stats_frame,
            text="Progress: 0/0",
            font=ctk.CTkFont(size=13, weight="bold")
        )
        self.progress_stat_label.grid(row=0, column=0, padx=10, pady=8)

        self.success_stat_label = ctk.CTkLabel(
            stats_frame,
            text="Success: 0",
            text_color="#48BB78",
            font=ctk.CTkFont(size=13, weight="bold")
        )
        self.success_stat_label.grid(row=0, column=1, padx=10, pady=8)

        self.error_stat_label = ctk.CTkLabel(
            stats_frame,
            text="Errors: 0",
            text_color="#F56565",
            font=ctk.CTkFont(size=13, weight="bold")
        )
        self.error_stat_label.grid(row=0, column=2, padx=10, pady=8)

        # 5. Status Log Box
        log_frame = ctk.CTkFrame(self, corner_radius=10)
        log_frame.grid(row=4, column=0, padx=20, pady=(10, 20), sticky="nsew")
        log_frame.grid_columnconfigure(0, weight=1)
        log_frame.grid_rowconfigure(1, weight=1)

        # Top bar inside log frame for Title, Export & Clear Buttons
        log_header_frame = ctk.CTkFrame(log_frame, fg_color="transparent")
        log_header_frame.grid(row=0, column=0, padx=15, pady=(10, 5), sticky="ew")
        log_header_frame.grid_columnconfigure(0, weight=1)

        log_label = ctk.CTkLabel(log_header_frame, text="Execution Logs:", font=ctk.CTkFont(weight="bold"))
        log_label.grid(row=0, column=0, sticky="w")

        # Buttons container on the right side of log header
        log_actions_frame = ctk.CTkFrame(log_header_frame, fg_color="transparent")
        log_actions_frame.grid(row=0, column=1, sticky="e")

        self.export_btn = ctk.CTkButton(
            log_actions_frame,
            text="Export Log",
            width=80,
            height=26,
            command=self.export_log,
            fg_color="#3182CE",
            hover_color="#2B6CB0"
        )
        self.export_btn.pack(side="left", padx=(0, 8))

        self.clear_btn = ctk.CTkButton(
            log_actions_frame,
            text="Clear Log",
            width=80,
            height=26,
            command=self.clear_log,
            fg_color="#4A5568",
            hover_color="#2D3748"
        )
        self.clear_btn.pack(side="left")

        self.log_textbox = ctk.CTkTextbox(log_frame, state="disabled", wrap="word")
        self.log_textbox.grid(row=1, column=0, padx=15, pady=(0, 15), sticky="nsew")

    def toggle_theme(self):
        if self.theme_switch.get() == 1:
            ctk.set_appearance_mode("Dark")
            self.theme_switch.configure(text="Dark Mode")
        else:
            ctk.set_appearance_mode("Light")
            self.theme_switch.configure(text="Light Mode")

    def toggle_random_mode(self):
        """Enables/disables relevant inputs depending on randomization mode."""
        if self.random_checkbox.get() == 1:
            self.time_entry.configure(state="disabled")
            self.min_entry.configure(state="normal")
            self.max_entry.configure(state="normal")
        else:
            self.time_entry.configure(state="normal")
            self.min_entry.configure(state="disabled")
            self.max_entry.configure(state="disabled")

    def clear_log(self):
        """Wipes the content of the log text box and resets calculation counters."""
        self.log_textbox.configure(state="normal")
        self.log_textbox.delete("1.0", "end")
        self.log_textbox.configure(state="disabled")
        self.reset_stats(0)

    def export_log(self):
        """Exports the execution log text to a .txt file."""
        log_content = self.log_textbox.get("1.0", "end-1c").strip()
        if not log_content:
            messagebox.showinfo("Export Log", "The log is currently empty. Nothing to export.")
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            initialfile=f"execution_log_{time.strftime('%Y%m%d_%H%M%S')}.txt",
            title="Export Execution Logs"
        )

        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(log_content + "\n")
                self.log(f"Logs successfully exported to: {os.path.basename(file_path)}")
            except Exception as e:
                messagebox.showerror("Export Error", f"Failed to save log file:\n{str(e)}")

    def log(self, message: str):
        """Thread-safe UI logger."""
        self.after(0, self._append_log, message)

    def _append_log(self, message: str):
        timestamp = time.strftime("[%H:%M:%S] ")
        self.log_textbox.configure(state="normal")
        self.log_textbox.insert("end", timestamp + message + "\n")
        self.log_textbox.see("end")
        self.log_textbox.configure(state="disabled")

    def update_stats_ui(self):
        """Thread-safe UI update for counters."""
        self.after(0, self._render_stats)

    def _render_stats(self):
        self.progress_stat_label.configure(text=f"Progress: {self.completed_count}/{self.total_target}")
        self.success_stat_label.configure(text=f"Success: {self.success_count}")
        self.error_stat_label.configure(text=f"Errors: {self.error_count}")

    def reset_stats(self, total: int):
        """Reset request counters for a new execution batch or on clear."""
        self.completed_count = 0
        self.success_count = 0
        self.error_count = 0
        self.total_target = total
        self.update_stats_ui()

    def set_running_state(self, is_running: bool):
        """Toggle button states based on active execution."""
        if is_running:
            self.run_btn.configure(state="disabled")
            self.install_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
        else:
            self.run_btn.configure(state="normal")
            self.install_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")

    def find_local_chromium_executable(self) -> str | None:
        """Searches for existing Chromium binaries (headless shell, full chrome, or local project folder)."""
        search_locations = []

        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            ms_pw_dir = os.path.join(local_app_data, "ms-playwright")
            if os.path.exists(ms_pw_dir):
                for folder in os.listdir(ms_pw_dir):
                    headless_path = os.path.join(ms_pw_dir, folder, "chrome-headless-shell-win64", "chrome-headless-shell.exe")
                    if os.path.exists(headless_path):
                        search_locations.append(headless_path)
                    chrome_path = os.path.join(ms_pw_dir, folder, "chrome-win64", "chrome.exe")
                    if os.path.exists(chrome_path):
                        search_locations.append(chrome_path)

        project_chrome = os.path.join(os.getcwd(), "chrome-win64", "chrome.exe")
        if os.path.exists(project_chrome):
            search_locations.append(project_chrome)

        return search_locations[0] if search_locations else None

    def install_browser(self):
        """Subprocess execution to download and install Playwright's Chromium."""
        self.log("Installing/verifying Chromium binary...")
        try:
            cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1
            )
            if process.stdout:
                for line in iter(process.stdout.readline, ''):
                    stripped = line.strip()
                    if stripped:
                        self.log(f"[Installer] {stripped}")
                process.stdout.close()
            process.wait()

            if process.returncode == 0:
                self.log("Chromium installation completed successfully.")
            else:
                self.log(f"Installation failed with exit code: {process.returncode}")
        except Exception as e:
            self.log(f"Installer Execution Error: {str(e)}")

    def start_install_thread(self):
        self.set_running_state(True)
        self.stop_btn.configure(state="disabled")
        threading.Thread(
            target=self._run_install_worker,
            daemon=True
        ).start()

    def _run_install_worker(self):
        try:
            self.install_browser()
        finally:
            self.after(0, lambda: self.set_running_state(False))

    def stop_worker(self):
        self.log("Stopping ongoing run... (will finish current cycle)")
        self.stop_requested.set()
        self.stop_btn.configure(state="disabled")

    def start_worker_thread(self):
        url = self.url_entry.get().strip()
        count_val_str = self.count_entry.get().strip()
        unit = self.unit_menu.get()
        unit_multiplier = 60 if unit == "Minutes" else 1
        is_random = self.random_checkbox.get() == 1

        if not url:
            self.log("ERROR: URL field is empty.")
            return

        if not (url.startswith("http://") or url.startswith("https://")):
            url = "https://" + url

        try:
            total_requests = int(count_val_str)
            if total_requests <= 0:
                raise ValueError
        except ValueError:
            self.log("ERROR: Enter a valid positive integer (N >= 1) for Total Requests.")
            return

        # Timing validation
        min_sec = 0.0
        max_sec = 0.0
        if is_random:
            try:
                min_val = float(self.min_entry.get().strip())
                max_val = float(self.max_entry.get().strip())
                if min_val < 0 or max_val < 0:
                    raise ValueError
                if min_val > max_val:
                    self.log("ERROR: Min wait time cannot be greater than Max wait time.")
                    return
                min_sec = min_val * unit_multiplier
                max_sec = max_val * unit_multiplier
            except ValueError:
                self.log("ERROR: Enter valid positive numbers for Min and Max ranges.")
                return
        else:
            try:
                fixed_val = float(self.time_entry.get().strip())
                if fixed_val < 0:
                    raise ValueError
                min_sec = max_sec = fixed_val * unit_multiplier
            except ValueError:
                self.log("ERROR: Enter a valid positive number for duration.")
                return

        self.stop_requested.clear()
        self.set_running_state(True)
        self.reset_stats(total_requests)

        threading.Thread(
            target=self.run_browser_task,
            args=(url, is_random, min_sec, max_sec, total_requests),
            daemon=True
        ).start()

    def launch_browser_instance(self, playwright_context):
        """Attempts to launch browser using found executable path, channel, or standard fallback."""
        exec_path = self.find_local_chromium_executable()
        if exec_path:
            self.log(f"Using binary at: {exec_path}")
            return playwright_context.chromium.launch(executable_path=exec_path, headless=True)
        
        try:
            return playwright_context.chromium.launch(channel="chromium", headless=True)
        except Exception:
            return playwright_context.chromium.launch(headless=True)

    def run_browser_task(self, url: str, is_random: bool, min_sec: float, max_sec: float, total_requests: int):
        if not self.find_local_chromium_executable():
            self.log("Chromium binary missing. Auto-installing before running request...")
            self.install_browser()

        self.log(f"Starting execution for {total_requests} request(s)...")

        try:
            with sync_playwright() as p:
                browser = self.launch_browser_instance(p)

                for iteration in range(1, total_requests + 1):
                    if self.stop_requested.is_set():
                        self.log(f"Stopped by user. Completed {self.completed_count}/{total_requests} requests.")
                        break

                    self.log(f"--- [Request {iteration}/{total_requests}] Navigating to: {url} ---")
                    
                    context = browser.new_context()
                    page = context.new_page()

                    try:
                        response = page.goto(url, timeout=30000, wait_until="load")

                        if response is not None:
                            status_code = response.status
                            status_text = response.status_text or "OK"
                            self.log(f"[{iteration}] HTTP Status: {status_code} ({status_text})")
                            self.log(f"[{iteration}] Resolved URL: {page.url}")
                            self.log(f"[{iteration}] Page Title: '{page.title()}'")

                            if status_code < 400:
                                self.success_count += 1
                            else:
                                self.error_count += 1
                        else:
                            self.log(f"[{iteration}] Received empty response object.")
                            self.error_count += 1

                        # Calculate dwell time (Randomized or Fixed)
                        wait_seconds = random.uniform(min_sec, max_sec) if is_random else min_sec

                        if wait_seconds > 0:
                            self.log(f"[{iteration}] Holding page open for {wait_seconds:.2f}s...")
                            elapsed = 0.0
                            step = 0.5
                            while elapsed < wait_seconds and not self.stop_requested.is_set():
                                time.sleep(step)
                                elapsed += step

                    except PlaywrightError as pe:
                        self.error_count += 1
                        error_msg = str(pe).splitlines()[0]
                        self.log(f"[{iteration}] Playwright Error: {error_msg}")
                    except Exception as req_err:
                        self.error_count += 1
                        self.log(f"[{iteration}] Request Error: {str(req_err)}")
                    finally:
                        self.completed_count += 1
                        self.update_stats_ui()
                        context.close()

                browser.close()
                if not self.stop_requested.is_set():
                    self.log(f"Completed: {self.success_count} succeeded, {self.error_count} failed.")

        except PlaywrightError as pe:
            error_msg = str(pe).splitlines()[0]
            self.log(f"Playwright Initialization Error: {error_msg}")
            if "Executable doesn't exist" in error_msg:
                self.log("Hint: Click 'Reinstall Browser' to fetch official binaries.")
        except Exception as e:
            self.log(f"Unexpected Error: {str(e)}")
        finally:
            self.after(0, lambda: self.set_running_state(False))


if __name__ == "__main__":
    app = HeadlessBrowserApp()
    app.mainloop()