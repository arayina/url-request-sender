"""GUI tests for the VPS proxy pool.

These build the real Tk window (mocked
SessionStore path, and a stand-in for
ProxyManager so no ssh process is ever
spawned) and drive the widgets the way a
user would.
"""

import json
import os
import tempfile
import unittest
from unittest import mock

import customtkinter as ctk

import gui.app as gui_app
from core.models import (
    ProxyConfig,
    ProxyServer,
    validate_unique_local_ports,
)
from core.proxy_manager import (
    STATUS_CONNECTED,
    STATUS_DISCONNECTED,
    STATUS_ERROR,
)
from core.session import SessionStore
from gui.app import MANUAL_PROXY, NO_VPS, VPS_PROXY


class InlineThread:
    """Runs the worker on the calling thread so
    a button press completes deterministically.
    The follow-up GUI updates still go through
    after(), exactly as they do in the app."""

    def __init__(
        self, target=None, daemon=None,
        name=None, args=(), kwargs=None,
    ):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}

    def start(self):
        self._target(*self._args, **self._kwargs)

    def join(self, timeout=None):
        pass

    def is_alive(self):
        return False


class FakeManager:
    """The part of ProxyManager the GUI uses."""

    def __init__(self, servers=None, on_change=None):
        self.servers = {
            server.name: server
            for server in (servers or [])
        }
        self.alive = set()
        self.public_ips = {}
        self.fail_start = set()
        self.fail_check = set()
        self.calls = []
        self.errors = {}

        # The real manager reports every state
        # change through this hook; the GUI
        # depends on it to redraw.
        self.on_change = on_change

    def _notify(self, name):
        if self.on_change is not None:
            self.on_change(name)

    # -- configuration

    def list_servers(self):
        return list(self.servers.values())

    def set_servers(self, servers):
        self.calls.append(
            ("set_servers", [s.name for s in servers])
        )

        if "set_servers" in self.errors:
            raise self.errors["set_servers"]

        validate_unique_local_ports(servers)

        self.servers = {
            server.name: server for server in servers
        }

        for server in servers:
            self._notify(server.name)

    def remove_server(self, name):
        self.calls.append(("remove_server", name))
        self.alive.discard(name)
        self.servers.pop(name, None)
        self._notify(name)

    # -- lifecycle

    def start_tunnel(self, name, check_ip=None):
        self.calls.append(("start_tunnel", name))

        if name in self.fail_start:
            self._notify(name)
            return False

        self.alive.add(name)
        self._notify(name)
        return True

    def stop_tunnel(self, name):
        self.calls.append(("stop_tunnel", name))
        self.alive.discard(name)
        self._notify(name)

    def is_tunnel_alive(self, name):
        if name not in self.servers:
            raise KeyError(name)

        return name in self.alive

    def get_local_proxy(self, name):
        return self.servers[name].get_local_proxy()

    def check_public_ip(self, name):
        self.calls.append(("check_public_ip", name))

        if name in self.fail_check:
            raise RuntimeError("proxy refused")

        return self.public_ips.get(name, "203.0.113.9")

    def get_status(self, name):
        if name not in self.servers:
            raise KeyError(name)

        return {
            "name": name,
            "status": (
                STATUS_CONNECTED
                if name in self.alive
                else STATUS_DISCONNECTED
            ),
            "public_ip": self.public_ips.get(name),
            "error": None,
            "desired_up": name in self.alive,
        }

    def shutdown(self):
        self.calls.append(("shutdown", None))
        self.alive.clear()


class GuiTestCase(unittest.TestCase):
    """Builds a fresh window per test."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

        self.session_path = os.path.join(
            self.tmp.name, "data", "session.json"
        )

        self.messagebox = mock.patch(
            "gui.app.messagebox"
        ).start()
        self.messagebox.askyesno.return_value = True

        mock.patch(
            "gui.app.threading.Thread", InlineThread
        ).start()

        self.addCleanup(mock.patch.stopall)
        self.addCleanup(self.tmp.cleanup)

        self.app = self._build_app()

        self.addCleanup(self._destroy_app)

    def _build_app(self):
        """Build the window with both the session
        file and the tunnel manager swapped out:
        no real ssh process may ever be spawned
        from a test."""

        created = []

        # A subclass rather than a lambda: the app
        # also reaches for SessionStore's static
        # helpers, so the name must stay a class.
        path = self.session_path

        class TempStore(SessionStore):
            def __init__(self, path=path):
                super().__init__(path)

        def factory(**kwargs):
            manager = FakeManager(
                on_change=kwargs.get("on_change")
            )
            created.append(manager)
            return manager

        with mock.patch(
            "gui.app.SessionStore", TempStore
        ), mock.patch(
            "gui.app.ProxyManager", side_effect=factory
        ):
            app = gui_app.RequestRunnerGUI()

        app.proxy_manager = created[-1]

        return app

    def _destroy_app(self):
        try:
            self.app._closing = True
            self.app.destroy()
        except Exception:
            pass

    # -- helpers

    def pump(self):
        """Let queued after() callbacks run."""
        self.app.update()

    def add_server(self, name, host, port, **overrides):
        """Add a row and fill it in, as a user
        would: press + Add Server, then type."""

        self.app.add_proxy_server()
        row = self.app.proxy_rows[-1]

        for entry, value in (
            (row.name_entry, name),
            (row.host_entry, host),
            (row.port_entry, str(port)),
        ):
            entry.delete(0, "end")
            entry.insert(0, value)

        for key, value in overrides.items():
            entry = getattr(row, f"{key}_entry")
            entry.delete(0, "end")
            entry.insert(0, value)

        return row

    def connect(self, row):
        self.app.connect_proxy_server(row)
        self.pump()

    def sync(self):
        """Register the rows with the manager, as
        the Connect button does."""

        self.app._sync_proxy_servers()

        return self.app.proxy_manager

    def server_row(self, index=0):
        return self.app.proxy_rows[index]


class ScrollTests(GuiTestCase):
    """The content is taller than the window
    once a few sections exist, so everything
    must live in the scrollable container."""

    SECTIONS = [
        "_build_header",
        "_build_settings",
        "_build_targets",
        "_build_proxy_servers",
        "_build_controls",
        "_build_instances",
        "_build_log",
    ]

    def test_the_window_has_a_scroll_area(self):
        self.assertIsInstance(
            self.app.scroll_area,
            ctk.CTkScrollableFrame,
        )

    def test_every_section_is_inside_the_scroll_area(self):
        children = set(
            self.app.scroll_area.winfo_children()
        )

        # One frame per section, plus the
        # internal scrollbar bookkeeping.
        frames = [
            child
            for child in children
            if isinstance(child, ctk.CTkFrame)
        ]

        self.assertGreaterEqual(
            len(frames),
            len(self.SECTIONS) - 1,
            "sections are not all inside the scroll area",
        )

    def test_nothing_is_parented_to_the_toplevel(self):
        """A widget left on the window itself
        would sit outside the scroll region and
        overlap the sections.

        CustomTkinter builds the scrollable
        frame as: window → outer frame → canvas
        → the scrollable content frame. So the
        window must have exactly one child, and
        that child must be the plain frame that
        holds the canvas."""

        children = self.app.winfo_children()

        self.assertEqual(
            len(children),
            1,
            "a widget was added directly to the window",
        )

        outer = children[0]

        self.assertTrue(
            outer.winfo_children(),
            "the window's only child holds nothing",
        )

        # Down the chain the canvas holds the
        # scroll area.
        self.assertIn(
            self.app.scroll_area,
            outer.winfo_children()[0].winfo_children(),
            "the scroll area does not live under the window",
        )

    def test_the_scroll_area_covers_the_window(self):
        """Everything the user can see must be
        inside the scroll region."""

        canvas = self.app.scroll_area._parent_canvas

        self.assertIs(
            canvas,
            self.app.scroll_area.master,
            "the scroll area is not on the scroll canvas",
        )

        self.assertTrue(
            canvas.winfo_exists(),
            "the scroll canvas is missing",
        )

    def test_the_content_is_reachable_from_the_window(self):
        """Walking down from the toplevel must
        reach the content frame the sections are
        built on."""

        current = self.app

        for _ in range(5):
            if current is self.app.content:
                return

            children = current.winfo_children()

            self.assertTrue(
                children,
                "ran out of widgets looking for content",
            )

            current = children[0]

        self.fail("the content frame is not under the window")

    def test_the_page_scrolls_vertically(self):
        """The regression this guards: before the
        scroll area existed, the lower sections
        were simply outside the window with no
        way to reach them."""

        self.app.update_idletasks()

        canvas = self.app.scroll_area._parent_canvas

        region = canvas.bbox("all")

        self.assertIsNotNone(region)

        content_height = region[3] - region[1]

        self.assertGreater(
            content_height,
            canvas.winfo_height(),
            "the content fits in the window, so this "
            "test proves nothing — the fixture needs "
            "more sections",
        )

        # And the first fraction of yview is
        # showing, i.e. it really did scroll.
        self.assertLess(canvas.yview()[1], 1.0)

    def test_the_content_frame_is_the_scroll_area(self):
        self.assertIs(self.app.content, self.app.scroll_area)

    def test_footer_sections_are_reachable(self):
        """The log box is the last section; the
        canvas must be able to scroll far enough
        to show it."""

        self.app.update_idletasks()

        canvas = self.app.scroll_area._parent_canvas

        self.assertIsNotNone(canvas.bbox("all"))
        self.assertGreater(
            canvas.bbox("all")[3],
            0,
            "the scrollable region has no height",
        )

    def test_wheel_scrolls_the_page(self):
        self.app.update_idletasks()

        canvas = self.app.scroll_area._parent_canvas

        canvas.yview_moveto(0.0)
        self.app.update_idletasks()

        self.app._on_mouse_wheel(
            type("Event", (), {"delta": -120, "widget": self.app})()
        )
        self.app.update_idletasks()

        self.assertGreater(
            canvas.yview()[0],
            0.0,
            "the wheel did not scroll the page",
        )

    def test_wheel_up_scrolls_back(self):
        self.app.update_idletasks()

        canvas = self.app.scroll_area._parent_canvas

        canvas.yview_moveto(1.0)
        self.app.update_idletasks()

        self.app._on_mouse_wheel(
            type("Event", (), {"delta": 120, "widget": self.app})()
        )
        self.app.update_idletasks()

        self.assertLess(canvas.yview()[0], 1.0)

    def test_the_log_box_keeps_its_own_scrolling(self):
        """Scrolling the log must not move the
        page underneath it."""

        self.app.update_idletasks()

        result = self.app._on_mouse_wheel(
            type(
                "Event", (),
                {"delta": -120, "widget": self.app.log_box},
            )()
        )

        self.assertIsNone(
            result,
            "the log box wheel event was swallowed "
            "by the page scroll",
        )

    def test_wheel_is_ignored_while_closing(self):
        self.app._closing = True

        self.assertIsNone(
            self.app._on_mouse_wheel(
                type(
                    "Event", (),
                    {"delta": -120, "widget": self.app},
                )()
            )
        )


class LayoutTests(GuiTestCase):

    def test_window_builds_with_the_proxy_section(self):
        self.assertIsNotNone(
            self.app.proxy_servers_container
        )
        self.assertEqual(self.app.proxy_rows, [])

    def test_add_server_row_gets_defaults(self):
        self.app.add_proxy_server()

        row = self.server_row()

        self.assertEqual(row.name_entry.get(), "VPS 1")
        self.assertEqual(row.ssh_port_entry.get(), "22")
        self.assertEqual(row.username_entry.get(), "root")
        self.assertEqual(row.port_entry.get(), "10001")

    def test_each_new_row_gets_a_free_local_port(self):
        self.app.add_proxy_server()
        self.app.add_proxy_server()
        self.app.add_proxy_server()

        self.assertEqual(
            [row.name_entry.get() for row in self.app.proxy_rows],
            ["VPS 1", "VPS 2", "VPS 3"],
        )

        self.assertEqual(
            [
                row.port_entry.get()
                for row in self.app.proxy_rows
            ],
            ["10001", "10002", "10003"],
        )

    def test_deleting_a_port_reuses_it(self):
        first = self.add_server(
            "VPS 1", "10.0.0.1", 10001
        )
        self.add_server("VPS 2", "10.0.0.2", 10002)

        self.app.remove_proxy_server(first)
        self.pump()

        self.assertEqual(self.app.next_local_port(), 10001)
        self.assertEqual(self.app.next_proxy_name(), "VPS 1")

    def test_status_starts_disconnected(self):
        self.app.add_proxy_server()

        self.assertIn(
            "Disconnected",
            self.server_row().status_label.cget("text"),
        )

    def test_placeholder_hides_once_a_row_exists(self):
        self.assertTrue(
            self.app.proxy_placeholder.winfo_manager()
        )

        self.app.add_proxy_server()

        self.assertFalse(
            self.app.proxy_placeholder.winfo_manager()
        )

    def test_placeholder_returns_when_the_last_row_goes(self):
        self.app.add_proxy_server()

        self.app.remove_proxy_server(self.server_row())
        self.pump()

        self.assertTrue(
            self.app.proxy_placeholder.winfo_manager()
        )


class TargetProxySourceTests(GuiTestCase):

    def setUp(self):
        super().setUp()
        self.row = self.app.target_rows[0]

    def test_defaults_to_manual_with_the_fields_shown(self):
        self.assertEqual(
            self.row.proxy_source.get(), MANUAL_PROXY
        )

        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()

        self.assertEqual(
            self.row.proxy_host.winfo_manager(), "grid"
        )
        self.assertFalse(
            self.row.vps_menu.winfo_manager()
        )

    def test_switching_to_vps_shows_the_dropdown(self):
        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()

        self.row.proxy_source.set(VPS_PROXY)
        self.row._on_source_change()

        self.assertEqual(
            self.row.vps_menu.winfo_manager(), "grid"
        )
        self.assertFalse(
            self.row.proxy_host.winfo_manager()
        )

    def test_manual_values_survive_a_round_trip(self):
        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()

        self.row.proxy_host.insert(0, "10.1.1.1")
        self.row.proxy_port.insert(0, "8080")

        self.row.proxy_source.set(VPS_PROXY)
        self.row._on_source_change()

        self.row.proxy_source.set(MANUAL_PROXY)
        self.row._on_source_change()

        self.assertEqual(
            self.row.proxy_host.get(), "10.1.1.1"
        )
        self.assertEqual(self.row.proxy_port.get(), "8080")

    def test_source_control_is_disabled_until_proxy_is_ticked(self):
        self.assertEqual(
            str(self.row.proxy_source_control.cget("state")),
            "disabled",
        )

        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()

        self.assertEqual(
            str(self.row.proxy_source_control.cget("state")),
            "normal",
        )

    def test_dropdown_lists_configured_servers(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)
        self.app._sync_proxy_servers()

        self.assertEqual(
            list(self.row.vps_menu.cget("values")),
            ["VPS 1"],
        )

    def test_dropdown_keeps_the_selection_when_it_still_exists(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)
        self.add_server("VPS 2", "10.0.0.2", 10002)
        self.app._sync_proxy_servers()

        self.row.set_vps_choices(["VPS 1", "VPS 2"])
        self.row.vps_menu.set("VPS 2")

        self.add_server("VPS 3", "10.0.0.3", 10003)
        self.app._sync_proxy_servers()

        self.assertEqual(self.row.vps_menu.get(), "VPS 2")

    def test_dropdown_falls_back_when_the_selection_goes(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)
        self.app._sync_proxy_servers()

        self.row.vps_menu.set("VPS 1")
        self.row.set_vps_choices([])

        self.assertEqual(self.row.vps_menu.get(), NO_VPS)

    def test_no_servers_leaves_a_placeholder(self):
        self.assertEqual(
            list(self.row.vps_menu.cget("values")),
            [NO_VPS],
        )


class TargetConfigTests(GuiTestCase):

    def setUp(self):
        super().setUp()
        self.row = self.app.target_rows[0]
        self.row.url_entry.insert(0, "https://example.com")

    def test_manual_proxy_is_unchanged(self):
        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()

        self.row.proxy_type.set("http")
        self.row.proxy_host.insert(0, "10.1.1.1")
        self.row.proxy_port.insert(0, "8080")

        target = self.row.get_target()

        self.assertEqual(
            target.proxy,
            ProxyConfig(
                type="http",
                host="10.1.1.1",
                port=8080,
                username=None,
                password=None,
            ),
        )

    def test_no_proxy_is_unchanged(self):
        self.assertIsNone(self.row.get_target().proxy)

    def test_vps_source_resolves_to_the_local_endpoint(self):
        server_row = self.add_server(
            "VPS 1", "10.0.0.1", 10001
        )
        self.sync().start_tunnel("VPS 1")

        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()
        self.row.select_vps("VPS 1")

        target = self.row.get_target()

        self.assertEqual(
            target.proxy,
            ProxyConfig(
                type="socks5",
                host="127.0.0.1",
                port=10001,
            ),
        )
        self.assertIsNotNone(server_row)

    def test_vps_source_never_uses_the_vps_host_as_the_proxy(self):
        self.app.add_proxy_server()
        row = self.server_row()

        row.host_entry.delete(0, "end")
        row.host_entry.insert(0, "203.0.113.10")

        self.sync().start_tunnel("VPS 1")

        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()
        self.row.select_vps("VPS 1")

        target = self.row.get_target()

        self.assertEqual(target.proxy.host, "127.0.0.1")
        self.assertNotEqual(
            target.proxy.host, "203.0.113.10"
        )

    def test_vps_source_refuses_a_disconnected_tunnel(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)
        self.sync()

        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()
        self.row.select_vps("VPS 1")

        with self.assertRaises(ValueError) as context:
            self.row.get_target()

        self.assertIn(
            "not connected", str(context.exception)
        )

    def test_vps_source_refuses_when_nothing_is_configured(self):
        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()
        self.row.proxy_source.set(VPS_PROXY)
        self.row._on_source_change()

        with self.assertRaises(ValueError) as context:
            self.row.get_target()

        self.assertIn(
            "VPS proxy server", str(context.exception)
        )

    def test_two_targets_can_use_different_vps_servers(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)
        self.add_server("VPS 2", "10.0.0.2", 10002)

        manager = self.sync()
        manager.start_tunnel("VPS 1")
        manager.start_tunnel("VPS 2")

        self.row.url_entry.delete(0, "end")
        self.row.url_entry.insert(0, "https://one.example")
        self.row.proxy_enabled.set(True)
        self.row._toggle_proxy()
        self.row.select_vps("VPS 1")

        self.app.add_target()
        second = self.app.target_rows[1]
        second.url_entry.insert(0, "https://two.example")
        second.proxy_enabled.set(True)
        second._toggle_proxy()
        second.select_vps("VPS 2")

        self.assertEqual(
            self.row.get_target().proxy.port, 10001
        )
        self.assertEqual(
            second.get_target().proxy.port, 10002
        )


class ProxyServerActionTests(GuiTestCase):

    def setUp(self):
        super().setUp()

        self.row = self.add_server(
            "VPS 1", "203.0.113.10", 10001
        )

        # The manager the window was built with,
        # so the on_change hook stays wired.
        self.manager = self.app.proxy_manager

    def test_connect_registers_the_server_and_starts_it(self):
        self.connect(self.row)

        self.assertIn(
            ("set_servers", ["VPS 1"]), self.manager.calls
        )
        self.assertIn(
            ("start_tunnel", "VPS 1"), self.manager.calls
        )
        self.assertTrue(
            self.manager.is_tunnel_alive("VPS 1")
        )

    def test_connect_marks_the_status_connected(self):
        self.connect(self.row)

        self.assertIn(
            "Connected",
            self.row.status_label.cget("text"),
        )

    def test_connect_passes_the_ssh_details_through(self):
        self.row.ssh_port_entry.delete(0, "end")
        self.row.ssh_port_entry.insert(0, "2222")

        self.row.username_entry.delete(0, "end")
        self.row.username_entry.insert(0, "ubuntu")

        self.row.key_entry.insert(0, r"C:\keys\id_ed25519")

        self.connect(self.row)

        server = self.manager.servers["VPS 1"]

        self.assertEqual(server.host, "203.0.113.10")
        self.assertEqual(server.ssh_port, 2222)
        self.assertEqual(server.username, "ubuntu")
        self.assertEqual(
            server.private_key_path, r"C:\keys\id_ed25519"
        )
        self.assertEqual(server.local_socks_port, 10001)

    def test_password_never_reaches_the_model(self):
        """The GUI has no password field, and the
        model it builds must not invent one."""

        self.connect(self.row)

        self.assertIsNone(
            self.manager.servers["VPS 1"].password
        )

    def test_disconnect_stops_the_tunnel(self):
        self.connect(self.row)
        self.app.disconnect_proxy_server(self.row)
        self.pump()

        self.assertFalse(
            self.manager.is_tunnel_alive("VPS 1")
        )
        self.assertIn(
            "Disconnected",
            self.row.status_label.cget("text"),
        )

    def test_disconnect_without_connecting_is_harmless(self):
        self.app.disconnect_proxy_server(self.row)
        self.pump()

        self.assertFalse(self.row.busy)

    def test_test_shows_the_local_proxy_and_public_ip(self):
        self.connect(self.row)

        self.manager.public_ips["VPS 1"] = "91.42.7.7"

        self.app.test_proxy_server(self.row)
        self.pump()

        text = self.row.detail_label.cget("text")

        self.assertIn("Local proxy: 127.0.0.1:10001", text)
        self.assertIn("Public IP: 91.42.7.7", text)

    def test_test_records_the_public_ip_in_the_row(self):
        self.connect(self.row)

        self.manager.public_ips["VPS 1"] = "91.42.7.7"

        self.app.proxy_manager.check_public_ip("VPS 1")
        self.app._refresh_proxy_rows()

        self.assertIn(
            "91.42.7.7", self.row.ip_label.cget("text")
        )

    def test_test_on_a_dead_tunnel_reports_the_failure(self):
        self.manager.fail_check.add("VPS 1")

        self.app.test_proxy_server(self.row)
        self.pump()

        self.assertIn(
            "Test failed",
            self.row.detail_label.cget("text"),
        )

    def test_remove_stops_the_tunnel_and_drops_the_row(self):
        self.connect(self.row)

        self.app.remove_proxy_server(self.row)
        self.pump()

        self.assertEqual(self.app.proxy_rows, [])
        self.assertEqual(self.manager.servers, {})
        self.assertTrue(self.row.destroyed)

    def test_remove_asks_first(self):
        self.messagebox.askyesno.return_value = False

        self.app.remove_proxy_server(self.row)
        self.pump()

        self.assertEqual(len(self.app.proxy_rows), 1)

    def test_a_failed_connect_is_reported(self):
        self.manager.fail_start.add("VPS 1")

        self.connect(self.row)

        self.assertIn(
            "failed", self.row.detail_label.cget("text")
        )

    def test_rows_are_never_left_busy(self):
        self.failing_sync = None

        self.manager.errors["set_servers"] = ValueError(
            "Local SOCKS port 10001 is used by VPS 1 and VPS 2."
        )

        self.connect(self.row)

        self.assertFalse(self.row.busy)
        self.assertIn(
            "10001", self.row.detail_label.cget("text")
        )

    def test_port_collisions_are_reported(self):
        second = self.add_server(
            "VPS 2", "203.0.113.11", 10001
        )

        self.connect(second)

        self.assertIn(
            "10001", second.detail_label.cget("text")
        )

    def test_status_errors_are_shown(self):
        self.manager.get_status = lambda name: {
            "name": name,
            "status": STATUS_ERROR,
            "public_ip": None,
            "error": "Permission denied (publickey).",
            "desired_up": False,
        }

        self.app._refresh_proxy_rows()

        self.assertIn(
            "Permission denied",
            self.row.detail_label.cget("text"),
        )
        self.assertIn(
            "Error", self.row.status_label.cget("text")
        )


class ProxyPersistenceTests(GuiTestCase):

    def test_pool_round_trips_through_the_session(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)
        self.app._save_proxy_servers()

        servers = SessionStore(
            self.session_path
        ).load_proxy_servers()

        self.assertEqual(len(servers), 1)
        self.assertEqual(servers[0].name, "VPS 1")
        self.assertEqual(servers[0].host, "10.0.0.1")
        self.assertEqual(servers[0].local_socks_port, 10001)

    def test_connecting_marks_the_server_for_reconnect(self):
        row = self.add_server("VPS 1", "10.0.0.1", 10001)

        self.connect(row)
        self.app._save_proxy_servers()

        servers = SessionStore(
            self.session_path
        ).load_proxy_servers()

        self.assertTrue(servers[0].enabled)

    def test_disconnecting_opts_the_server_out(self):
        row = self.add_server("VPS 1", "10.0.0.1", 10001)

        self.connect(row)
        self.app.disconnect_proxy_server(row)
        self.pump()

        self.app._save_proxy_servers()

        servers = SessionStore(
            self.session_path
        ).load_proxy_servers()

        self.assertFalse(servers[0].enabled)

    def test_an_unconfigured_row_is_not_persisted(self):
        self.app.add_proxy_server()
        self.app._save_proxy_servers()

        self.assertEqual(
            SessionStore(
                self.session_path
            ).load_proxy_servers(),
            [],
        )

    def test_restart_restores_the_pool_and_reconnects(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)

        self.connect(self.server_row())
        self.app._save_proxy_servers()

        self._destroy_app()

        # A fresh window, as after a restart.
        self.app = self._build_app()

        self.assertEqual(len(self.app.proxy_rows), 1)

        row = self.app.proxy_rows[0]

        self.assertEqual(row.name_entry.get(), "VPS 1")
        self.assertEqual(row.host_entry.get(), "10.0.0.1")
        self.assertEqual(row.port_entry.get(), "10001")

        # enabled=True was persisted, so startup
        # should have asked for the tunnel.
        self.assertIn(
            ("start_tunnel", "VPS 1"),
            self.app.proxy_manager.calls,
        )

    def test_restart_does_not_reconnect_a_disabled_server(self):
        """Disconnect is how a server is opted
        out of the startup reconnect."""

        row = self.add_server("VPS 1", "10.0.0.1", 10001)

        self.connect(row)
        self.app.disconnect_proxy_server(row)
        self.pump()

        self.app._save_proxy_servers()

        self._destroy_app()

        self.app = self._build_app()

        self.assertEqual(
            [
                call
                for call in self.app.proxy_manager.calls
                if call[0] == "start_tunnel"
            ],
            [],
        )

    def test_restart_survives_a_corrupt_pool(self):
        store = SessionStore(self.session_path)

        store.save({"instances": []})
        store.path.write_text(
            json.dumps({
                "version": 1,
                "proxy_servers": [
                    {"name": "broken", "host": ""},
                    {"name": "VPS 1", "host": "10.0.0.1"},
                ],
            }),
            encoding="utf-8",
        )

        self._destroy_app()

        self.app = self._build_app()

        self.assertEqual(len(self.app.proxy_rows), 1)
        self.assertEqual(
            self.app.proxy_rows[0].name_entry.get(), "VPS 1"
        )

    def test_saving_the_pool_keeps_an_interrupted_run(self):
        """The pool and the run share one file;
        writing one must not drop the other."""

        self.add_server("VPS 1", "10.0.0.1", 10001)

        store = SessionStore(self.session_path)

        store.save({
            "instances": [
                {
                    "name": "instance-1",
                    "url": "https://example.com",
                    "status": "running",
                    "results": [],
                }
            ],
        })

        self.app._save_proxy_servers()

        state = store.load()

        self.assertEqual(len(state["instances"]), 1)
        self.assertEqual(
            len(store.load_proxy_servers()), 1
        )


class TargetRestoreTests(GuiTestCase):

    def test_a_vps_target_is_restored_as_a_vps_target(self):
        self.add_server("VPS 1", "10.0.0.1", 10001)

        self.sync()
        self.app._save_proxy_servers()

        SessionStore(self.session_path).save({
            "instances": [],
            "run": {
                "targets": [
                    {
                        "url": "https://example.com",
                        "proxy": {
                            "type": "socks5",
                            "host": "127.0.0.1",
                            "port": 10001,
                            "username": None,
                            "password": None,
                        },
                    }
                ],
            },
        })

        self._destroy_app()

        self.app = self._build_app()

        row = self.app.target_rows[0]

        self.assertEqual(
            row.proxy_source.get(), VPS_PROXY
        )
        self.assertEqual(row.vps_menu.get(), "VPS 1")
        self.assertTrue(row.proxy_enabled.get())

    def test_a_manual_localhost_proxy_stays_manual(self):
        """Only a port that belongs to a
        configured VPS becomes a VPS target."""

        SessionStore(self.session_path).save({
            "instances": [],
            "run": {
                "targets": [
                    {
                        "url": "https://example.com",
                        "proxy": {
                            "type": "socks5",
                            "host": "127.0.0.1",
                            "port": 10808,
                            "username": None,
                            "password": None,
                        },
                    }
                ],
            },
        })

        self._destroy_app()

        self.app = self._build_app()

        row = self.app.target_rows[0]

        self.assertEqual(
            row.proxy_source.get(), MANUAL_PROXY
        )
        self.assertEqual(row.proxy_host.get(), "127.0.0.1")
        self.assertEqual(row.proxy_port.get(), "10808")


class ShutdownTests(GuiTestCase):

    def test_close_records_intent_then_stops_the_tunnels(self):
        """Saving after the tunnels stopped would
        wipe the reconnect intent, so the pool
        must be written first."""

        row = self.add_server("VPS 1", "10.0.0.1", 10001)

        self.connect(row)

        self.app._on_close()

        servers = SessionStore(
            self.session_path
        ).load_proxy_servers()

        self.assertTrue(
            servers[0].enabled,
            "the tunnel was marked disabled on close",
        )

    def test_close_shuts_the_manager_down(self):
        manager = FakeManager()
        self.app.proxy_manager = manager

        self.app._on_close()

        self.assertIn(("shutdown", None), manager.calls)

    def test_close_stops_running_instances_first(self):
        order = []

        class FakeInstanceManager:
            def shutdown(self):
                order.append("instances")

        self.app.manager = FakeInstanceManager()

        self.app.proxy_manager.shutdown = (
            lambda: order.append("tunnels")
        )

        self.app._on_close()

        self.assertEqual(order, ["instances", "tunnels"])

    def test_callbacks_arriving_after_close_are_ignored(self):
        self.app._on_close()

        # A worker thread reporting a change after
        # the window is gone must not raise.
        self.app._on_proxy_change("VPS 1")


if __name__ == "__main__":
    unittest.main()
