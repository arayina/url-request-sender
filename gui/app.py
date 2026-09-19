import re
import threading

import customtkinter as ctk
from tkinter import filedialog, messagebox
from pathlib import Path
import tkinter as tk
from core.manager import InstanceManager
from core.models import (
    ProxyConfig,
    ProxyServer,
    RunConfig,
    TargetConfig,
)
from core.proxy_manager import (
    STATUS_CONNECTED,
    STATUS_CONNECTING,
    STATUS_DISCONNECTED,
    STATUS_ERROR,
    ProxyManager,
)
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

# Tunnel status colors and labels
PROXY_STATUS_COLORS = {
    STATUS_DISCONNECTED: "#9E9E9E",
    STATUS_CONNECTING: "#4A9EDE",
    STATUS_CONNECTED: "#7CB342",
    STATUS_ERROR: "#E5484D",
}

PROXY_STATUS_LABELS = {
    STATUS_DISCONNECTED: "Disconnected",
    STATUS_CONNECTING: "Connecting",
    STATUS_CONNECTED: "Connected",
    STATUS_ERROR: "Error",
}

MANUAL_PROXY = "Manual"
VPS_PROXY = "VPS Proxy"
NO_VPS = "No VPS configured"
ALL_LOGS = "All logs"

# Explicit colours keep empty-field hints visible before focus/hover in
# both built-in appearance modes.
PLACEHOLDER_TEXT_COLOR = ("#667085", "#AAB4C5")

# The first local SOCKS port offered to a new
# server; each additional server takes the
# next free one.
DEFAULT_LOCAL_SOCKS_PORT = 10001

LOG_LEVEL_PATTERN = re.compile(
    r"^\[.*?\] \[.*?\] (INFO|WARNING|ERROR): "
)

def enable_entry_clipboard(entry):
    """Enable reliable clipboard shortcuts and a context menu for CTkEntry."""

    # CTkEntry wraps a real tkinter Entry internally.
    text_entry = entry._entry

    def copy():
        try:
            selection = text_entry.selection_get()
        except tk.TclError:
            return

        text_entry.clipboard_clear()
        text_entry.clipboard_append(selection)

    def cut():
        try:
            selection = text_entry.selection_get()
        except tk.TclError:
            return

        text_entry.clipboard_clear()
        text_entry.clipboard_append(selection)

        try:
            text_entry.delete("sel.first", "sel.last")
        except tk.TclError:
            pass

    def paste():
        try:
            text = text_entry.clipboard_get()
        except tk.TclError:
            return

        try:
            text_entry.delete("sel.first", "sel.last")
        except tk.TclError:
            pass

        text_entry.insert("insert", text)

    def select_all():
        text_entry.select_range(0, "end")
        text_entry.icursor("end")

    # -------------------------------------------------
    # Keyboard shortcuts
    # -------------------------------------------------

    def handle_ctrl_key(event):
        # Windows/Tk key state:
        # 0x0004 = Control key is pressed

        if not (event.state & 0x0004):
            return

        # V = 86 -> Paste
        if event.keycode == 86:
            paste()
            return "break"

        # C = 67 -> Copy
        if event.keycode == 67:
            copy()
            return "break"

        # X = 88 -> Cut
        if event.keycode == 88:
            cut()
            return "break"

        # A = 65 -> Select All
        if event.keycode == 65:
            select_all()
            return "break"

    text_entry.bind(
        "<KeyPress>",
        handle_ctrl_key,
        add="+"
    )

    # Shift + Insert -> Paste
    def handle_shift_insert(event):
        paste()
        return "break"

    text_entry.bind(
        "<Shift-Insert>",
        handle_shift_insert,
        add="+"
    )

    # -------------------------------------------------
    # Right-click context menu
    # -------------------------------------------------

    menu = tk.Menu(
        entry,
        tearoff=0
    )

    menu.add_command(
        label="Cut",
        command=cut
    )

    menu.add_command(
        label="Copy",
        command=copy
    )

    menu.add_command(
        label="Paste",
        command=paste
    )

    menu.add_separator()

    menu.add_command(
        label="Select All",
        command=select_all
    )

    def show_menu(event):
        try:
            menu.tk_popup(
                event.x_root,
                event.y_root
            )
        finally:
            menu.grab_release()

    text_entry.bind(
        "<Button-3>",
        show_menu,
        add="+"
    )
class TargetRow:
    def __init__(
        self, parent, index, remove_callback, app=None
    ):
        self.index = index
        self.remove_callback = remove_callback
        self.app = app

        self.frame = ctk.CTkFrame(parent)
        self.frame.pack(fill="x", padx=8, pady=6)

        self.frame.grid_columnconfigure(2, weight=1)
        self.frame.grid_columnconfigure(4, weight=1)

        ctk.CTkLabel(
            self.frame, text=f"Target {index}", width=70
        ).grid(row=0, column=0, padx=6, pady=6)

        self.name_entry = ctk.CTkEntry(
            self.frame,
            placeholder_text="Instance name (optional)",
            placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
            width=190,
        )
        self.name_entry.grid(
            row=0, column=1, padx=6, pady=6, sticky="ew"
        )

        self.url_entry = ctk.CTkEntry(
            self.frame,
            placeholder_text="https://example.com",
            placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
        )
        
        enable_entry_clipboard(self.url_entry)
        
        self.url_entry.grid(
            row=0, column=2, columnspan=2,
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

        # Row 1: where this target's proxy comes
        # from. The manual fields below are
        # unchanged — the VPS option only changes
        # which source supplies the ProxyConfig
        # the browser receives.
        ctk.CTkLabel(
            self.frame, text="Proxy source", width=90
        ).grid(row=1, column=0, padx=6, pady=6, sticky="w")

        self.proxy_source = ctk.StringVar(value=MANUAL_PROXY)

        self.proxy_source_control = ctk.CTkSegmentedButton(
            self.frame,
            values=[MANUAL_PROXY, VPS_PROXY],
            variable=self.proxy_source,
            command=self._on_source_change,
        )
        self.proxy_source_control.grid(
            row=1, column=1, padx=6, pady=6, sticky="w"
        )

        self.vps_menu = ctk.CTkOptionMenu(
            self.frame,
            values=[NO_VPS],
            state="disabled",
        )
        self.vps_menu.set(NO_VPS)

        # Row 2: the manual proxy fields. They
        # are built once here and laid out by
        # _layout_proxy_fields, which shows either
        # these or the VPS dropdown, never both.
        self.proxy_type = ctk.CTkOptionMenu(
            self.frame,
            values=["socks5", "http", "https"],
            width=100,
            state="disabled",
        )
        self.proxy_type.set("socks5")

        self.proxy_host = ctk.CTkEntry(
            self.frame, placeholder_text="127.0.0.1", state="disabled",
            placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
        )

        self.proxy_port = ctk.CTkEntry(
            self.frame, placeholder_text="10808", state="disabled", width=90,
            placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
        )

        self.proxy_username = ctk.CTkEntry(
            self.frame, placeholder_text="Username", state="disabled",
            placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
        )

        self.proxy_password = ctk.CTkEntry(
            self.frame, placeholder_text="Password",
            state="disabled", show="*",
            placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
        )

        self._layout_proxy_fields()
        self._toggle_proxy()

    def _on_source_change(self, value=None):
        self._layout_proxy_fields()
        self._toggle_proxy()

    def _layout_proxy_fields(self):
        """Show the manual proxy fields or the
        VPS dropdown, never both."""

        for widget in (
            self.proxy_type,
            self.proxy_host,
            self.proxy_port,
            self.proxy_username,
            self.proxy_password,
        ):
            widget.grid_forget()

        self.vps_menu.grid_forget()

        if self.proxy_source.get() == MANUAL_PROXY:
            self.proxy_type.grid(row=2, column=0, padx=6, pady=6)
            self.proxy_host.grid(
                row=2, column=1, padx=6, pady=6, sticky="ew"
            )
            self.proxy_port.grid(row=2, column=2, padx=6, pady=6)
            self.proxy_username.grid(
                row=2, column=3, padx=6, pady=6, sticky="ew"
            )
            self.proxy_password.grid(
                row=2, column=4, padx=6, pady=6, sticky="ew"
            )
            return

        self.vps_menu.grid(
            row=2, column=0, columnspan=5,
            padx=6, pady=6, sticky="ew",
        )

    def set_vps_choices(self, names):
        """Refresh the VPS dropdown, keeping the
        current choice while it still exists."""

        current = self.vps_menu.get()

        if not names:
            self.vps_menu.configure(values=[NO_VPS])
            self.vps_menu.set(NO_VPS)
            return

        self.vps_menu.configure(values=list(names))

        if current not in names:
            self.vps_menu.set(names[0])

    def select_vps(self, name):
        """Preselect a VPS and switch this row to
        the VPS source (used when restoring)."""

        self.set_vps_choices([name])

        self.proxy_source.set(VPS_PROXY)
        self.vps_menu.set(name)

        self._layout_proxy_fields()
        self._toggle_proxy()

    def _toggle_proxy(self):
        enabled = self.proxy_enabled.get()
        manual = self.proxy_source.get() == MANUAL_PROXY

        manual_state = (
            "normal" if enabled and manual else "disabled"
        )

        for widget in (
            self.proxy_type,
            self.proxy_host,
            self.proxy_port,
            self.proxy_username,
            self.proxy_password,
        ):
            widget.configure(state=manual_state)

        self.proxy_source_control.configure(
            state="normal" if enabled else "disabled"
        )

        self.vps_menu.configure(
            state=(
                "normal"
                if enabled and not manual
                else "disabled"
            )
        )

    def get_target(self):
        url = self.url_entry.get().strip()

        if not url:
            raise ValueError(f"Target {self.index}: URL cannot be empty.")

        if not (url.startswith("http://") or url.startswith("https://")):
            raise ValueError(
                f"Target {self.index}: URL must start with http:// or https://."
            )

        if not self.proxy_enabled.get():
            return TargetConfig(
                url=url, name=self._instance_name()
            )

        if self.proxy_source.get() == VPS_PROXY:
            return TargetConfig(
                url=url,
                proxy=self._vps_proxy(),
                name=self._instance_name(),
            )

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
        return TargetConfig(
            url=url,
            proxy=proxy,
            name=self._instance_name(),
        )

    def _instance_name(self) -> str | None:
        return self.name_entry.get().strip() or None

    def _vps_proxy(self) -> ProxyConfig:
        """The proxy endpoint of the selected VPS.

        The manager owns the tunnel; this only
        asks it for the ordinary ProxyConfig the
        browser would have received anyway."""

        name = self.vps_menu.get()
        manager = getattr(self.app, "proxy_manager", None)

        if manager is None or name in ("", NO_VPS):
            raise ValueError(
                f"Target {self.index}: add a VPS proxy server "
                f"and select it here."
            )

        try:
            alive = manager.is_tunnel_alive(name)

        except KeyError:
            alive = False

        if not alive:
            raise ValueError(
                f"Target {self.index}: VPS proxy '{name}' is not "
                f"connected. Connect it in the Proxy Servers "
                f"section first."
            )

        return manager.get_local_proxy(name)

    def destroy(self):
        self.frame.destroy()


class ProxyServerRow:
    """One configured VPS: its SSH connection
    details, the state of its SOCKS tunnel, and
    the controls that drive it."""

    FIELD_LABELS = [
        ("Name", "VPS 1"),
        ("Host / IP", "203.0.113.10"),
        ("SSH Port", "22"),
        ("Username", "root"),
        ("Private Key (optional)", r"C:\Users\me\.ssh\id_ed25519"),
        ("Local SOCKS Port", "10001"),
    ]

    def __init__(self, parent, app, server=None):
        self.app = app
        self.busy = False
        self.destroyed = False

        self.frame = ctk.CTkFrame(parent)
        self.frame.pack(fill="x", pady=6)

        for col in range(len(self.FIELD_LABELS)):
            self.frame.grid_columnconfigure(col, weight=1)

        self.entries = []

        for col, (label, placeholder) in enumerate(
            self.FIELD_LABELS
        ):
            ctk.CTkLabel(self.frame, text=label).grid(
                row=0, column=col,
                padx=6, pady=(8, 2), sticky="w"
            )

            entry = ctk.CTkEntry(
                self.frame,
                placeholder_text=placeholder,
                placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
            )
            entry.grid(
                row=1, column=col,
                padx=6, pady=(0, 6), sticky="ew"
            )

            self.entries.append(entry)

        (
            self.name_entry,
            self.host_entry,
            self.ssh_port_entry,
            self.username_entry,
            self.key_entry,
            self.port_entry,
        ) = self.entries

        # A file picker for the key path: typing a
        # Windows path by hand is error-prone.
        self.browse_button = ctk.CTkButton(
            self.frame,
            text="...",
            width=30,
            height=20,
            command=self._browse_key,
        )
        self.browse_button.grid(
            row=0, column=4, padx=6, pady=(8, 2), sticky="e"
        )

        for entry, value in zip(
            self.entries, self._default_values(server)
        ):
            entry.insert(0, value)

        self.status_label = ctk.CTkLabel(
            self.frame,
            text="Status: Disconnected",
            text_color=PROXY_STATUS_COLORS[
                STATUS_DISCONNECTED
            ],
        )
        self.status_label.grid(
            row=2, column=0, columnspan=2,
            padx=6, pady=(0, 8), sticky="w"
        )

        self.ip_label = ctk.CTkLabel(
            self.frame, text="Public IP: —"
        )
        self.ip_label.grid(
            row=2, column=2, columnspan=2,
            padx=6, pady=(0, 8), sticky="w"
        )

        buttons = ctk.CTkFrame(
            self.frame, fg_color="transparent"
        )
        buttons.grid(
            row=2, column=4, columnspan=2,
            padx=6, pady=(0, 8), sticky="e"
        )

        self.connect_button = ctk.CTkButton(
            buttons,
            text="Connect",
            width=85,
            command=lambda: app.connect_proxy_server(self),
        )
        self.connect_button.grid(
            row=0, column=0, padx=(0, 4)
        )

        self.disconnect_button = ctk.CTkButton(
            buttons,
            text="Disconnect",
            width=95,
            fg_color="#C53030",
            hover_color="#9B2C2C",
            command=lambda: app.disconnect_proxy_server(self),
        )
        self.disconnect_button.grid(
            row=0, column=1, padx=(0, 4)
        )

        self.test_button = ctk.CTkButton(
            buttons,
            text="Test",
            width=70,
            command=lambda: app.test_proxy_server(self),
        )
        self.test_button.grid(
            row=0, column=2, padx=(0, 4)
        )

        self.remove_button = ctk.CTkButton(
            buttons,
            text="Remove",
            width=85,
            fg_color="#4A4A4A",
            hover_color="#5A5A5A",
            command=lambda: app.remove_proxy_server(self),
        )
        self.remove_button.grid(row=0, column=3)

        # Holds a test result or a failure reason;
        # hidden while there is nothing to say.
        self.detail_label = ctk.CTkLabel(
            self.frame,
            text="",
            justify="left",
            wraplength=1150,
        )

    def _default_values(self, server):
        if server is not None:
            return [
                server.name,
                server.host,
                str(server.ssh_port),
                server.username,
                server.private_key_path or "",
                str(server.local_socks_port),
            ]

        return [
            self.app.next_proxy_name(),
            "",
            "22",
            "root",
            "",
            str(self.app.next_local_port()),
        ]

    def _browse_key(self):
        path = filedialog.askopenfilename(
            parent=self.frame,
            title="Select an SSH private key",
        )

        if not path:
            return

        self.key_entry.delete(0, "end")
        self.key_entry.insert(0, path)

    def get_server(self) -> ProxyServer:
        """Build the model for this row.

        The SSH password is never collected here:
        the supported authentication is a private
        key referenced by path."""

        try:
            ssh_port = int(
                self.ssh_port_entry.get().strip()
            )
        except ValueError as exc:
            raise ValueError(
                "SSH port must be an integer."
            ) from exc

        try:
            local_port = int(
                self.port_entry.get().strip()
            )
        except ValueError as exc:
            raise ValueError(
                "Local SOCKS port must be an integer."
            ) from exc

        return ProxyServer(
            name=self.name_entry.get().strip(),
            host=self.host_entry.get().strip(),
            ssh_port=ssh_port,
            username=self.username_entry.get().strip(),
            local_socks_port=local_port,
            private_key_path=(
                self.key_entry.get().strip() or None
            ),
        )

    def is_configured(self) -> bool:
        """A row without a host is still being
        filled in and is not a server yet."""

        return bool(self.host_entry.get().strip())

    def set_busy(self, busy: bool):
        if self.destroyed:
            return

        self.busy = busy

        state = "disabled" if busy else "normal"

        for button in (
            self.connect_button,
            self.disconnect_button,
            self.test_button,
            self.remove_button,
        ):
            button.configure(state=state)

    def apply_status(self, snapshot: dict):
        if self.destroyed:
            return

        status = snapshot.get(
            "status", STATUS_DISCONNECTED
        )

        self.status_label.configure(
            text=(
                "Status: "
                + PROXY_STATUS_LABELS.get(status, status)
            ),
            text_color=PROXY_STATUS_COLORS.get(
                status, PROXY_STATUS_COLORS[STATUS_DISCONNECTED]
            ),
        )

        public_ip = snapshot.get("public_ip")

        self.ip_label.configure(
            text=f"Public IP: {public_ip or '—'}"
        )

        error = snapshot.get("error")

        if error:
            self.show_detail(error, error=True)

    def show_detail(self, message: str, error=False):
        if self.destroyed:
            return

        self.detail_label.configure(
            text=message,
            text_color="#E5484D" if error else "#9E9E9E",
        )
        self.detail_label.grid(
            row=3, column=0, columnspan=6,
            padx=6, pady=(0, 8), sticky="w"
        )

    def clear_detail(self):
        if self.destroyed:
            return

        self.detail_label.configure(text="")
        self.detail_label.grid_forget()

    def destroy(self):
        self.destroyed = True
        self.frame.destroy()


class RequestRunnerGUI(ctk.CTk):
    def __init__(self):
        super().__init__()

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")

        self.title("URL Request Sender")
        self.geometry("1280x820")
        self.minsize(1080, 640)

        self.manager = None
        self.target_rows = []
        self.proxy_rows = []
        self.running = False
        self.monitor_job = None
        self._closing = False
        self.log_filter = ctk.StringVar(value=ALL_LOGS)
        self._log_filter_options = []
        self._log_filter_instances = {}

        self.session_store = SessionStore()

        # One manager owns every SSH tunnel. It is
        # created before the Proxy Servers section
        # so that section always has something to
        # talk to, and it reports changes back
        # through on_change so the rows can redraw
        # while a tunnel comes up.
        self.proxy_manager = ProxyManager(
            on_change=self._on_proxy_change
        )

        # Everything lives inside a scrollable
        # container. The sections stack up past
        # the height of the window once a few VPS
        # rows exist, and without this the lower
        # ones are simply unreachable.
        self.scroll_area = ctk.CTkScrollableFrame(
            self, fg_color="transparent"
        )
        self.scroll_area.pack(
            fill="both", expand=True, padx=0, pady=0
        )

        # The sections are built against this, not
        # against the window itself.
        self.content = self.scroll_area

        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_columnconfigure(1, weight=2)

        self._build_header()
        self._build_settings()
        self._build_targets()
        self._build_proxy_servers()
        self._build_controls()
        self._build_instances()
        self._build_log()

        self.add_target()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._restore_session()

        # The scroll region only settles once the
        # widgets exist, so do this last.
        self.after_idle(self._bind_mouse_wheel)

    # ---------------------------------
    # Scrolling
    # ---------------------------------

    def _bind_mouse_wheel(self):
        """Scroll with the wheel anywhere in the
        window.

        CTkScrollableFrame only reacts while the
        pointer is over the frame itself, which
        for a full-window form means almost
        never. Binding on the toplevel catches
        the event wherever it happens, and
        returning "break" stops it from being
        handled twice — which would scroll at
        double speed."""

        self.bind_all(
            "<MouseWheel>", self._on_mouse_wheel, add="+"
        )

        # X11 (Linux) reports wheel movement as
        # button presses rather than a delta.
        self.bind_all(
            "<Button-4>", self._on_mouse_wheel_linux, add="+"
        )
        self.bind_all(
            "<Button-5>", self._on_mouse_wheel_linux, add="+"
        )

    def _on_mouse_wheel(self, event):
        if self._closing:
            return

        # A disabled entry has no use for the
        # wheel, and the log box scrolls itself.
        if self._wheel_goes_elsewhere(event.widget):
            return

        self.scroll_area._parent_canvas.yview_scroll(
            -1 if event.delta > 0 else 1, "units"
        )

        return "break"

    def _on_mouse_wheel_linux(self, event):
        if self._closing:
            return

        if self._wheel_goes_elsewhere(event.widget):
            return

        self.scroll_area._parent_canvas.yview_scroll(
            -1 if event.num == 4 else 1, "units"
        )

        return "break"

    @staticmethod
    def _wheel_goes_elsewhere(widget) -> bool:
        """True when the wheel belongs to a widget
        that scrolls on its own."""

        return isinstance(widget, ctk.CTkTextbox)

    def _build_header(self):
        frame = ctk.CTkFrame(self.content, corner_radius=10)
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
        frame = ctk.CTkFrame(self.content, corner_radius=10)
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
            placeholder_text_color=PLACEHOLDER_TEXT_COLOR,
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
        outer = ctk.CTkFrame(self.content, corner_radius=10)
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

    def _build_proxy_servers(self):
        frame = ctk.CTkFrame(self.content, corner_radius=10)
        frame.grid(
            row=2, column=0, columnspan=2,
            padx=16, pady=8, sticky="ew"
        )
        frame.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(frame, fg_color="transparent")
        header.grid(
            row=0, column=0, padx=12, pady=(10, 6), sticky="ew"
        )
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Proxy Servers (SSH SOCKS5)",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header,
            text=(
                "Each VPS gets its own tunnel on "
                "127.0.0.1; nothing is exposed on the "
                "server."
            ),
        ).grid(row=1, column=0, sticky="w")

        self.add_server_button = ctk.CTkButton(
            header,
            text="+ Add Server",
            width=110,
            command=self.add_proxy_server,
        )
        self.add_server_button.grid(
            row=0, column=1, rowspan=2,
            padx=(8, 0), sticky="e"
        )

        self.proxy_servers_container = ctk.CTkFrame(
            frame, fg_color="transparent"
        )
        self.proxy_servers_container.grid(
            row=1, column=0, padx=12, pady=(0, 10), sticky="ew"
        )

        self.proxy_placeholder = ctk.CTkLabel(
            self.proxy_servers_container,
            text="No VPS proxy servers configured.",
            text_color=STATUS_COLORS["idle"],
        )
        self.proxy_placeholder.pack(anchor="w", padx=4, pady=2)

    def _build_controls(self):
        frame = ctk.CTkFrame(self.content, corner_radius=10)
        frame.grid(row=3, column=0, columnspan=2, padx=16, pady=8, sticky="ew")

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
        frame = ctk.CTkFrame(self.content, corner_radius=10)
        frame.grid(row=4, column=0, columnspan=2, padx=16, pady=8, sticky="ew")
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
        frame = ctk.CTkFrame(self.content, corner_radius=10)
        frame.grid(
            row=5, column=0, columnspan=2,
            padx=16, pady=(8, 16), sticky="ew"
        )
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame,
            text="Execution log",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, padx=12, pady=(10, 6), sticky="w")

        self.log_filter_menu = ctk.CTkOptionMenu(
            frame,
            values=[ALL_LOGS],
            variable=self.log_filter,
            command=self._on_log_filter_changed,
            width=300,
        )
        self.log_filter_menu.grid(
            row=0, column=1, padx=12, pady=(10, 6), sticky="e"
        )

        self.log_box = ctk.CTkTextbox(
            frame, height=180, state="disabled", wrap="word"
        )
        self.log_box.grid(
            row=1, column=0, columnspan=2,
            padx=12, pady=(0, 12), sticky="ew"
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

    def _on_log_filter_changed(self, _selection=None):
        """Redraw immediately when the user chooses a URL log."""

        self.refresh_logs()

    def add_target(self):
        row = TargetRow(
            self.targets_container,
            len(self.target_rows) + 1,
            self.remove_target,
            app=self,
        )
        self.target_rows.append(row)

        self.refresh_proxy_choices()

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

    # ---------------------------------
    # VPS proxy servers
    # ---------------------------------

    def next_proxy_name(self) -> str:
        used = {
            row.name_entry.get().strip()
            for row in self.proxy_rows
        }

        index = 1

        while f"VPS {index}" in used:
            index += 1

        return f"VPS {index}"

    def next_local_port(self) -> int:
        """The lowest local SOCKS port no other
        row claims: two tunnels cannot share one
        port, and the model rejects collisions."""

        used = set()

        for row in self.proxy_rows:
            try:
                used.add(int(row.port_entry.get().strip()))
            except ValueError:
                continue

        port = DEFAULT_LOCAL_SOCKS_PORT

        while port in used:
            port += 1

        return port

    def add_proxy_server(self):
        row = ProxyServerRow(
            self.proxy_servers_container, self
        )
        self.proxy_rows.append(row)

        self.proxy_placeholder.pack_forget()

        self.log(
            "Added a VPS proxy row: fill in the host, "
            "then press Connect."
        )

    def _registered_servers(self) -> list[ProxyServer]:
        """The rows that describe a usable server.

        A row with no host is still being filled
        in, so it is left out rather than
        rejected."""

        servers = []

        for row in self.proxy_rows:
            if row.destroyed or not row.is_configured():
                continue

            servers.append(row.get_server())

        return servers

    def _sync_proxy_servers(self) -> list[ProxyServer]:
        """Push the rows into the manager.

        The manager compares each entry with what
        it already has, so an edited row restarts
        its tunnel and a removed row has its
        tunnel stopped."""

        servers = self._registered_servers()

        self.proxy_manager.set_servers(servers)

        self.refresh_proxy_choices()

        return servers

    def refresh_proxy_choices(self):
        """Keep every target's VPS dropdown in
        step with the configured servers."""

        names = [
            server.name
            for server in self.proxy_manager.list_servers()
        ]

        for row in self.target_rows:
            row.set_vps_choices(names)

    def _run_proxy_action(self, row, action, label):
        """Run a tunnel operation off the main
        thread.

        Connecting waits for ssh, and ssh can
        take seconds; the window must stay
        responsive throughout."""

        if row.busy:
            return

        row.set_busy(True)

        def worker():
            try:
                action()

            except Exception as error:
                # The message is built here and
                # passed as a default argument: the
                # name `error` is cleared when the
                # except block ends, so a lambda that
                # read it later would raise
                # NameError instead of reporting.
                message = f"{label} failed: {error}"

                self.log(message)

                self.after(
                    0,
                    lambda message=message: row.show_detail(
                        message, error=True
                    ),
                )

            finally:
                self.after(0, row.set_busy, False)

        threading.Thread(
            target=worker, daemon=True
        ).start()

    def _tunnel_error(self, name: str) -> str | None:
        """Whatever reason the manager recorded
        for a tunnel, if any."""

        try:
            return self.proxy_manager.get_status(name).get(
                "error"
            )

        except (KeyError, AttributeError):
            return None

    def connect_proxy_server(self, row):
        def action():
            self._sync_proxy_servers()

            name = row.name_entry.get().strip()

            self.log(f"Connecting VPS proxy '{name}'...")

            if self.proxy_manager.start_tunnel(name):
                self.log(f"VPS proxy '{name}' connected.")
                self.after(0, row.clear_detail)
                return

            self.log(f"VPS proxy '{name}' failed to connect.")

            # The manager reports why (missing key,
            # refused connection, closed port); show
            # that rather than a bare failure.
            reason = self._tunnel_error(name)

            message = f"Connect failed for '{name}'."

            if reason:
                message = f"{message} {reason}"

            self.after(
                0,
                lambda message=message: row.show_detail(
                    message, error=True
                ),
            )

        self._run_proxy_action(row, action, "Connect")

    def disconnect_proxy_server(self, row):
        def action():
            name = row.name_entry.get().strip()

            self.log(f"Disconnecting VPS proxy '{name}'...")

            try:
                self.proxy_manager.stop_tunnel(name)

            except KeyError:
                # Never connected, so there is no
                # tunnel to stop.
                pass

            self.log(f"VPS proxy '{name}' disconnected.")

        self._run_proxy_action(row, action, "Disconnect")

    def test_proxy_server(self, row):
        """Check the public IP this VPS presents,
        through its local SOCKS endpoint."""

        def action():
            self._sync_proxy_servers()

            name = row.name_entry.get().strip()

            proxy = self.proxy_manager.get_local_proxy(name)

            public_ip = self.proxy_manager.check_public_ip(
                name
            )

            message = (
                f"Local proxy: {proxy.host}:{proxy.port}"
                f" / Public IP: {public_ip}"
            )

            self.log(f"VPS proxy '{name}': {message}")

            self.after(0, lambda: row.show_detail(message))

        self._run_proxy_action(row, action, "Test")

    def remove_proxy_server(self, row):
        if row.busy:
            return

        name = row.name_entry.get().strip() or "this server"

        confirmed = messagebox.askyesno(
            "Remove proxy server",
            f"Remove '{name}' and stop its tunnel?",
        )

        if not confirmed:
            return

        row.set_busy(True)

        def worker():
            try:
                self.proxy_manager.remove_server(name)

            except KeyError:
                # The row was never registered.
                pass

            except Exception as error:
                self.log(
                    f"Could not remove '{name}': {error}"
                )

            self.after(0, self._drop_proxy_row, row)

        threading.Thread(
            target=worker, daemon=True
        ).start()

    def _drop_proxy_row(self, row):
        if row in self.proxy_rows:
            self.proxy_rows.remove(row)

        row.destroy()

        if not self.proxy_rows:
            self.proxy_placeholder.pack(
                anchor="w", padx=4, pady=2
            )

        self.refresh_proxy_choices()
        self._save_proxy_servers()

        self.log("VPS proxy removed.")

    def _on_proxy_change(self, name: str):
        """Called by the manager, from whichever
        worker thread changed a tunnel."""

        if self._closing:
            return

        try:
            self.after(0, self._refresh_proxy_rows)

        except Exception:
            # The window is going away; a redraw
            # is neither possible nor needed.
            pass

    def _refresh_proxy_rows(self):
        for row in self.proxy_rows:
            if row.destroyed:
                continue

            name = row.name_entry.get().strip()

            try:
                snapshot = self.proxy_manager.get_status(
                    name
                )

            except KeyError:
                # Not registered yet.
                continue

            row.apply_status(snapshot)

    def _save_proxy_servers(self):
        """Persist the pool.

        `enabled` records whether the tunnel
        should be brought back up at the next
        launch: connecting a server enables it,
        disconnecting opts it out."""

        servers = []

        for row in self.proxy_rows:
            if row.destroyed or not row.is_configured():
                continue

            try:
                server = row.get_server()

            except ValueError:
                continue

            try:
                snapshot = self.proxy_manager.get_status(
                    server.name
                )
                server.enabled = bool(
                    snapshot.get("desired_up")
                )

            except KeyError:
                pass

            servers.append(server)

        try:
            self.session_store.save_proxy_servers(servers)

        except Exception as error:
            self.log(f"Could not save proxy servers: {error}")

    def _load_proxy_servers(self):
        """Restore the pool and bring back the
        tunnels that were connected when the
        application last closed."""

        servers = self.session_store.load_proxy_servers()

        if not servers:
            return

        for server in servers:
            row = ProxyServerRow(
                self.proxy_servers_container, self, server
            )
            self.proxy_rows.append(row)

        self.proxy_placeholder.pack_forget()

        try:
            self._sync_proxy_servers()

        except ValueError as error:
            # A hand-edited session can hold two
            # servers on one port; the pool is
            # still usable, so say so and carry on.
            self.log(f"Proxy server configuration: {error}")

        self._auto_connect_servers(servers)

    def _auto_connect_servers(self, servers):
        names = [
            server.name
            for server in servers
            if server.enabled
        ]

        if not names:
            return

        self.log(
            f"Reconnecting {len(names)} VPS proxy "
            f"server(s)..."
        )

        def worker():
            for name in names:
                try:
                    self.proxy_manager.start_tunnel(name)

                except Exception as error:
                    self.log(
                        f"Could not connect '{name}': {error}"
                    )

        threading.Thread(
            target=worker, daemon=True
        ).start()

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

        # The VPS pool is independent of the run,
        # so restore it first: the target rows
        # restored below need the configured
        # servers to offer in their dropdowns.
        self._load_proxy_servers()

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

        name = target.get("name", "")

        if name:
            row.name_entry.delete(0, "end")
            row.name_entry.insert(0, name)

        proxy = target.get("proxy")

        if proxy:
            row.proxy_enabled.set(True)

            vps_name = self._vps_for_proxy(proxy)

            if vps_name is not None:
                row.select_vps(vps_name)
                return

            # Enable the fields before filling
            # them: a disabled entry silently
            # ignores insert(), which is how the
            # restored proxy used to go missing.
            row._toggle_proxy()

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

    def _vps_for_proxy(self, proxy: dict) -> str | None:
        """A VPS-backed target is persisted as the
        ordinary SOCKS endpoint the browser used.
        Recognise it again by that local port, so
        a restored run keeps using the same server
        instead of silently turning it into a
        manual proxy."""

        if proxy.get("type") != "socks5":
            return None

        if proxy.get("host") != "127.0.0.1":
            return None

        try:
            port = int(proxy.get("port"))

        except (TypeError, ValueError):
            return None

        for server in self.proxy_manager.list_servers():
            if server.local_socks_port == port:
                return server.name

        return None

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

        self._update_log_filter_options()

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
                    TargetConfig(
                        url=target.url,
                        proxy=warp_proxy,
                        name=target.name,
                    )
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
        self._update_log_filter_options()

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
            # Bound here, not read from the closure:
            # `error` is cleared when the except
            # block ends.
            message = f"Stop error: {error}"

            self.after(
                0, lambda message=message: self.log(message)
            )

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

        self._update_log_filter_options()
        all_logs = []
        selected_instance = self._log_filter_instances.get(
            self.log_filter.get()
        )

        for instance in self.manager.list_instances():
            if (
                selected_instance is not None
                and instance.config.name != selected_instance
            ):
                continue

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
                    if selected_instance is None:
                        all_logs.append(
                            f"===== {log_file.name} ====="
                        )
                    all_logs.extend(
                        content.splitlines()
                    )

            except OSError as error:
                if selected_instance is None:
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

    def _update_log_filter_options(self):
        """Keep the log selector aligned with the active instances."""

        instances = self.manager.list_instances() if self.manager else []
        options = [ALL_LOGS]
        names = {}

        for instance in instances:
            label = (
                f"{instance.config.name} | "
                f"{instance.config.url}"
            )
            options.append(label)
            names[label] = instance.config.name

        self._log_filter_instances = names

        if options != self._log_filter_options:
            self.log_filter_menu.configure(values=options)
            self._log_filter_options = options

        if self.log_filter.get() not in options:
            self.log_filter.set(ALL_LOGS)

    def clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def log(self, message):
        if self._closing:
            return

        self.after(0, self._append_log, message)

    def _append_log(self, message):
        # App-wide messages (for example, "All instances started")
        # have no single URL, so keep them in the aggregate view only.
        if self.log_filter.get() != ALL_LOGS:
            return

        self.log_box.configure(state="normal")
        self.log_box.insert(
            "end", message + "\n", self._tag_for_line(message)
        )
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _on_close(self):
        """Shutdown order matters.

        Request instances stop first, then the
        pool is persisted — which records which
        tunnels should come back at the next
        launch — and only then are the tunnels
        themselves stopped. Doing it the other
        way round would clear that intent, and
        leaving it any later would orphan
        ssh.exe processes."""

        self._closing = True

        if self.manager:
            try:
                self.manager.shutdown()
            except Exception:
                pass

        try:
            self._save_proxy_servers()
        except Exception:
            pass

        try:
            self.proxy_manager.shutdown()
        except Exception:
            pass

        self.destroy()


def main():
    app = RequestRunnerGUI()
    app.mainloop()


if __name__ == "__main__":
    main()
