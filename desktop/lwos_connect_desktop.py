#!/usr/bin/env python3
"""LWOS Connect desktop UI prototype (GTK 4).

This is a presentation shell. It intentionally uses sample/empty states until
an explicit adapter to the existing continuity daemon is implemented.
"""

from pathlib import Path
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, Gio

APP_ID = "com.lightningweb.lwosconnect"
BASE = Path(__file__).resolve().parent

NAV_ITEMS = [
    ("overview", "⌂", "Overview"),
    ("devices", "▦", "Devices"),
    ("files", "⇄", "Files"),
    ("notifications", "◉", "Notifications"),
    ("second-screen", "▣", "Second Screen"),
    ("shortcuts", "⌘", "Shortcuts"),
]

CSS = """
* { font-family: Inter, 'Noto Sans', sans-serif; }
window { background: #101522; color: #F3F6FC; }
.shell { background: #101522; }
.sidebar { background: #141D2B; border-right: 1px solid #29384D; padding: 22px 14px; }
.brand-kicker { color: #61D9E8; font-size: 10px; font-weight: 800; letter-spacing: 2px; }
.brand-title { color: #F3F6FC; font-size: 23px; font-weight: 750; }
.nav-button { color: #A8B4C7; background: transparent; border-radius: 12px; padding: 11px 13px; min-height: 42px; text-align: left; }
.nav-button:hover { background: #202D40; color: #F3F6FC; }
.nav-button.active { color: #F3F6FC; background: #26364B; border: 1px solid #3B5870; }
.nav-glyph { color: #61D9E8; font-size: 17px; min-width: 24px; }
.topbar { padding: 18px 28px; border-bottom: 1px solid #29384D; background: #121A28; }
.page-title { color: #F3F6FC; font-size: 24px; font-weight: 720; }
.muted { color: #A8B4C7; }
.status-pill { color: #A8B4C7; background: #202D40; border: 1px solid #34445C; border-radius: 20px; padding: 7px 12px; font-size: 11px; }
.content { padding: 26px 30px 32px; }
.hero { background: linear-gradient(125deg, #1D3046, #20243E); border: 1px solid #3A536B; border-radius: 22px; padding: 25px; }
.eyebrow { color: #61D9E8; font-size: 10px; font-weight: 800; letter-spacing: 1.7px; }
.hero-title { color: #F3F6FC; font-size: 27px; font-weight: 760; }
.card { background: #1D293B; border: 1px solid #34445C; border-radius: 18px; padding: 17px; }
.card-title { color: #F3F6FC; font-size: 14px; font-weight: 700; }
.card-value { color: #F3F6FC; font-size: 25px; font-weight: 750; }
.accent { color: #61D9E8; }
.action-button { background: #61D9E8; color: #101522; border-radius: 12px; padding: 10px 16px; font-weight: 700; }
.action-button:hover { background: #8CE8F0; color: #101522; }
.secondary-button { background: #26364B; color: #F3F6FC; border: 1px solid #40536D; border-radius: 12px; padding: 10px 14px; }
.device-icon { background: #26364B; color: #61D9E8; border-radius: 13px; padding: 10px; font-size: 20px; }
.empty-icon { color: #729BFF; font-size: 30px; }
.section-title { color: #F3F6FC; font-size: 17px; font-weight: 700; }
.footer-note { color: #8292A9; font-size: 10px; }
"""


def label(text, css=None):
    widget = Gtk.Label(label=text)
    widget.set_xalign(0)
    if css:
        widget.add_css_class(css)
    return widget


def card_box():
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
    box.add_css_class("card")
    return box


class ConnectWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="LWOS Connect")
        self.set_default_size(1180, 780)
        self.set_size_request(820, 600)
        self.current_page = "overview"
        self.nav_buttons = {}

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.add_css_class("shell")
        self.set_child(root)

        sidebar = self.build_sidebar()
        sidebar.set_size_request(218, -1)
        root.append(sidebar)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.append(main)
        main.append(self.build_topbar())

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(140)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        main.append(self.stack)

        for key, _, title in NAV_ITEMS:
            self.stack.add_named(self.build_page(key, title), key)
        self.stack.add_named(self.build_page("settings", "Settings"), "settings")
        self.show_page("overview")

    def build_sidebar(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        side.add_css_class("sidebar")
        brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        brand.set_margin_bottom(28)
        brand.append(label("LIGHTNINGWEB", "brand-kicker"))
        brand.append(label("Connect", "brand-title"))
        side.append(brand)

        for key, glyph, title in NAV_ITEMS:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.append(label(glyph, "nav-glyph"))
            row.append(label(title))
            button = Gtk.Button(child=row)
            button.add_css_class("nav-button")
            button.set_hexpand(True)
            button.connect("clicked", lambda _b, page=key: self.show_page(page))
            side.append(button)
            self.nav_buttons[key] = button

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        side.append(spacer)
        settings = Gtk.Button(label="⚙   Settings")
        settings.add_css_class("nav-button")
        settings.connect("clicked", lambda _b: self.show_page("settings"))
        side.append(settings)
        side.append(label("LWOS CONNECT  ·  DESIGN PREVIEW", "footer-note"))
        return side

    def build_topbar(self):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        bar.add_css_class("topbar")
        self.page_heading = label("Overview", "page-title")
        bar.append(self.page_heading)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)
        bar.append(label("●  Desktop preview · daemon not connected", "status-pill"))
        return bar

    def build_page(self, key, title):
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        page.add_css_class("content")
        scroller.set_child(page)

        if key == "overview":
            hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            hero.add_css_class("hero")
            hero.append(label("YOUR DEVICES, IN SYNC", "eyebrow"))
            hero.append(label("One workspace.\nAll your devices.", "hero-title"))
            hero.append(label("Move files, continue tasks and work across your LightningWeb devices.", "muted"))
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            add = Gtk.Button(label="＋  Add a device")
            add.add_css_class("action-button")
            add.connect("clicked", lambda _b: self.show_page("devices"))
            actions.append(add)
            explore = Gtk.Button(label="Explore features")
            explore.add_css_class("secondary-button")
            explore.connect("clicked", lambda _b: self.show_page("files"))
            actions.append(explore)
            hero.append(actions)
            page.append(hero)

            stats = Gtk.Grid(column_spacing=12, row_spacing=12)
            for col, (name, value, note) in enumerate([
                ("Connected devices", "0", "No active links yet"),
                ("Transfers", "—", "Transfer history appears here"),
                ("Continuity", "Ready", "Waiting for a device"),
            ]):
                box = card_box()
                box.append(label(name, "muted"))
                box.append(label(value, "card-value"))
                box.append(label(note, "footer-note"))
                stats.attach(box, col, 0, 1, 1)
            page.append(stats)

            header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            header.append(label("Your devices", "section-title"))
            header.append(label("  ·  Devices will appear when the desktop service is connected", "muted"))
            page.append(header)
            empty = card_box()
            empty.set_halign(Gtk.Align.FILL)
            empty.set_valign(Gtk.Align.CENTER)
            empty.set_margin_top(4)
            empty.append(label("▦", "empty-icon"))
            empty.append(label("No devices connected", "card-title"))
            empty.append(label("Pair your phone or tablet to start sharing across your LWOS ecosystem.", "muted"))
            page.append(empty)

            page.append(label("Quick actions", "section-title"))
            grid = Gtk.Grid(column_spacing=12, row_spacing=12)
            for i, (glyph, name, desc, target) in enumerate([
                ("⇄", "File sharing", "Send and receive files", "files"),
                ("◉", "Notifications", "See alerts from your devices", "notifications"),
                ("▣", "Second Screen", "Use another display", "second-screen"),
                ("⌘", "Shortcuts", "Trigger desktop actions", "shortcuts"),
            ]):
                box = card_box()
                box.append(label(glyph, "accent"))
                box.append(label(name, "card-title"))
                box.append(label(desc, "muted"))
                button = Gtk.Button(label="Open")
                button.add_css_class("secondary-button")
                button.connect("clicked", lambda _b, p=target: self.show_page(p))
                box.append(button)
                grid.attach(box, i % 2, i // 2, 1, 1)
            page.append(grid)

        elif key == "devices":
            page.append(label("Connect your devices", "section-title"))
            page.append(label("Discover nearby LWOS devices or add one manually. The discovery adapter will be connected to the existing Python daemon in a later integration step.", "muted"))
            box = card_box()
            box.append(label("No devices discovered", "card-title"))
            box.append(label("Start the LWOS Connect daemon and pair a device to populate this view.", "muted"))
            page.append(box)
            add = Gtk.Button(label="＋  Add device manually")
            add.add_css_class("action-button")
            page.append(add)

        elif key == "files":
            page.append(label("Multi-device files", "section-title"))
            page.append(label("A unified place to browse local and remote files, send items and monitor transfers.", "muted"))
            row = Gtk.Grid(column_spacing=12)
            for col, heading in enumerate(["This computer", "Connected device"]):
                box = card_box()
                box.append(label("▤", "accent"))
                box.append(label(heading, "card-title"))
                box.append(label("File browser integration pending", "muted"))
                row.attach(box, col, 0, 1, 1)
            page.append(row)
            page.append(label("Transfer queue", "section-title"))
            queue = card_box()
            queue.append(label("Nothing transferring", "card-title"))
            queue.append(label("Active transfers and history will appear here.", "muted"))
            page.append(queue)

        elif key == "notifications":
            page.append(label("Notification center", "section-title"))
            box = card_box()
            box.append(label("You're all caught up", "card-title"))
            box.append(label("Mirrored notifications from paired devices will appear here.", "muted"))
            page.append(box)

        elif key == "second-screen":
            page.append(label("Second Screen", "section-title"))
            box = card_box()
            box.append(label("Extend your workspace", "card-title"))
            box.append(label("Choose a connected device to start a display session. Screen transport and controls are not wired into this UI prototype yet.", "muted"))
            start = Gtk.Button(label="Select a device")
            start.add_css_class("action-button")
            page.append(box)
            page.append(start)

        elif key == "shortcuts":
            page.append(label("Your shortcuts", "section-title"))
            page.append(label("Create quick actions for the apps and workflows you use most.", "muted"))
            box = card_box()
            box.append(label("No shortcuts configured", "card-title"))
            box.append(label("Your saved desktop actions will be shown here.", "muted"))
            page.append(box)

        else:
            page.append(label("Settings", "section-title"))
            for heading, desc in [
                ("Appearance", "LWOS Aurora theme · system accent integration planned"),
                ("Connections", "Discovery and connection preferences"),
                ("Permissions", "Control what paired devices can access"),
                ("About LWOS Connect", "Version and open-source acknowledgements"),
            ]:
                box = card_box()
                box.append(label(heading, "card-title"))
                box.append(label(desc, "muted"))
                page.append(box)

        return scroller

    def show_page(self, page):
        self.current_page = page
        self.stack.set_visible_child_name(page)
        self.page_heading.set_text("Settings" if page == "settings" else dict((k, t) for k, _, t in NAV_ITEMS).get(page, "Overview"))
        for key, button in self.nav_buttons.items():
            button.set_css_classes(["nav-button", "active"] if key == page else ["nav-button"])


class ConnectApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        window = self.props.active_window or ConnectWindow(self)
        window.present()


if __name__ == "__main__":
    raise SystemExit(ConnectApp().run())
