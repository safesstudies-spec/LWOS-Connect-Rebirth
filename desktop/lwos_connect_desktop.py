#!/usr/bin/env python3
"""LWOS Connect Desktop — GTK4 control centre for the existing continuity daemon."""

from pathlib import Path
import os
import socket
import subprocess
import sys
import time
import shutil
import threading

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, Gio, GLib

APP_ID = "com.lightningweb.lwosconnect"
HERE = Path(__file__).resolve().parent
DAEMON = HERE.parent / "daemon" / "lwos_continuity_daemon.py"
STATE = Path.home() / ".local" / "state" / "lwos-connect"
LOG = STATE / "daemon.log"
ANDROID_PROJECT = HERE.parent / "android-project"
APK_DEBUG = ANDROID_PROJECT / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
PORTS = {
    "Continuity": 59213,
    "File transfer": 59214,
    "Second Screen": 59215,
}
CSS = """
window { background: #101522; color: #F3F6FC; }
* { font-family: Inter, 'Noto Sans', sans-serif; }
.sidebar { background: #141D2B; border-right: 1px solid #34445C; padding: 22px 16px; }
.brand-kicker { color: #61D9E8; font-size: 10px; font-weight: 800; letter-spacing: 2px; }
.brand-title { color: #F3F6FC; font-size: 25px; font-weight: 800; }
.nav-button { color: #A8B4C7; background: transparent; border-radius: 10px; padding: 10px 12px; }
.nav-button:hover, .nav-button.active { color: #F3F6FC; background: #26364B; }
.topbar { padding: 18px 26px; background: #121A28; border-bottom: 1px solid #29384D; }
.page-title { font-size: 23px; font-weight: 750; }
.content { padding: 24px 28px; }
.hero { background: #1D293B; border: 1px solid #40536D; border-radius: 20px; padding: 22px; }
.eyebrow { color: #61D9E8; font-size: 10px; font-weight: 800; letter-spacing: 1.6px; }
.hero-title { font-size: 27px; font-weight: 800; }
.card { background: #1D293B; border: 1px solid #34445C; border-radius: 16px; padding: 16px; }
.card-title { font-size: 15px; font-weight: 750; }
.muted { color: #A8B4C7; }
.small { color: #8292A9; font-size: 11px; }
.status-pill { background: #26364B; border: 1px solid #40536D; border-radius: 18px; padding: 7px 12px; color: #A8B4C7; }
.primary { background: #61D9E8; color: #101522; border-radius: 11px; padding: 9px 16px; font-weight: 750; }
.primary:hover { background: #8CE8F0; color: #101522; }
.secondary { background: #26364B; color: #F3F6FC; border: 1px solid #40536D; border-radius: 11px; padding: 9px 14px; }
.entry { background: #151F30; color: #F3F6FC; border: 1px solid #40536D; border-radius: 9px; padding: 9px; }
.log-view { background: #0C111B; color: #C9D6E8; border: 1px solid #34445C; border-radius: 12px; padding: 12px; font-family: monospace; }
.good { color: #69D6A5; } .warn { color: #F0C674; } .bad { color: #F08B8B; }
"""

def lbl(text, css=None, wrap=False):
    w = Gtk.Label(label=text)
    w.set_xalign(0)
    w.set_wrap(wrap)
    if css:
        w.add_css_class(css)
    return w

def card():
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
    b.add_css_class("card")
    return b

def port_open(port, host="127.0.0.1", timeout=0.35):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False

def local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 53))
            return s.getsockname()[0]
    except OSError:
        return "Unavailable"

class ConnectWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="LWOS Connect")
        self.set_default_size(1120, 760)
        self.set_size_request(760, 560)
        self.process = None
        self.page = "overview"
        self.nav = {}
        self.root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.set_child(self.root)
        self.root.append(self.build_sidebar())
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.root.append(main)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        top.add_css_class("topbar")
        self.heading = lbl("Overview", "page-title")
        top.append(self.heading)
        spacer = Gtk.Box(); spacer.set_hexpand(True); top.append(spacer)
        self.overall = lbl("Checking services…", "status-pill")
        top.append(self.overall)
        main.append(top)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_hexpand(True); self.stack.set_vexpand(True)
        main.append(self.stack)
        for key, title in [("overview","Overview"),("devices","Devices"),("build","Build & Install"),("diagnostics","Diagnostics"),("settings","Settings")]:
            self.stack.add_named(self.build_page(key), key)
        self.show_page("overview")
        GLib.timeout_add_seconds(2, self.refresh)
        self.refresh()

    def build_sidebar(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        side.add_css_class("sidebar")
        brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        brand.set_margin_bottom(25)
        brand.append(lbl("LIGHTNINGWEB", "brand-kicker"))
        brand.append(lbl("Connect", "brand-title"))
        side.append(brand)
        for key, title, glyph in [
            ("overview","Overview","⌂"),("devices","Devices","▦"),
            ("build","Build & Install","⇧"),("diagnostics","Diagnostics","⌁"),("settings","Settings","⚙")
        ]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.append(lbl(glyph))
            row.append(lbl(title))
            btn = Gtk.Button(child=row)
            btn.add_css_class("nav-button")
            btn.set_hexpand(True)
            btn.connect("clicked", lambda _b, p=key: self.show_page(p))
            side.append(btn); self.nav[key] = btn
        spacer = Gtk.Box(); spacer.set_vexpand(True); side.append(spacer)
        side.append(lbl("AURORA DESKTOP 0.3", "small"))
        return side

    def build_page(self, key):
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        page.add_css_class("content")
        scroller.set_child(page)

        if key == "overview":
            hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
            hero.add_css_class("hero")
            hero.append(lbl("YOUR DEVICES, IN SYNC", "eyebrow"))
            hero.append(lbl("One workspace. All your devices.", "hero-title"))
            hero.append(lbl("Control the LWOS Connect background service, check its ports and troubleshoot your phone-to-computer connection.", "muted", True))
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
            self.start_btn = Gtk.Button(label="▶  Start service"); self.start_btn.add_css_class("primary")
            self.start_btn.connect("clicked", self.start_service)
            self.stop_btn = Gtk.Button(label="■  Stop service"); self.stop_btn.add_css_class("secondary")
            self.stop_btn.connect("clicked", self.stop_service)
            actions.append(self.start_btn); actions.append(self.stop_btn)
            hero.append(actions); page.append(hero)
            grid = Gtk.Grid(column_spacing=12, row_spacing=12)
            self.service_card = card()
            self.service_card.append(lbl("Background service", "muted"))
            self.service_value = lbl("Checking…", "card-title")
            self.service_card.append(self.service_value)
            self.service_note = lbl("The daemon runs quietly behind this window.", "small")
            self.service_card.append(self.service_note)
            grid.attach(self.service_card,0,0,1,1)
            net = card(); net.append(lbl("Computer network address","muted"))
            self.ip_value = lbl(local_ip(),"card-title"); net.append(self.ip_value)
            net.append(lbl("Use this address when adding the computer manually on Android.","small",True))
            grid.attach(net,1,0,1,1)
            page.append(grid)
            page.append(lbl("Service ports", "card-title"))
            self.port_rows = {}
            port_grid = Gtk.Grid(column_spacing=12,row_spacing=10)
            for i,(name,port) in enumerate(PORTS.items()):
                c=card(); c.append(lbl(name,"card-title")); c.append(lbl(f"TCP port {port}","muted"))
                status=lbl("Checking…","warn"); c.append(status)
                self.port_rows[name]=status
                port_grid.attach(c,i,0,1,1)
            page.append(port_grid)
            page.append(lbl("Quick troubleshooting", "card-title"))
            tips=card()
            tips.append(lbl("If your phone cannot find this computer:", "card-title"))
            for t in [
                "Connect both devices to the same Wi-Fi network, or use USB/ADB where supported.",
                "Allow LWOS Connect through your Linux firewall on TCP ports 59213–59215.",
                "If automatic discovery is unavailable, use Add device manually and enter the computer's LAN IP.",
                "The Android app must be open and its pairing flow must be started from the phone."
            ]: tips.append(lbl("•  "+t,"muted",True))
            page.append(tips)

        elif key == "devices":
            page.append(lbl("Add a device", "card-title"))
            page.append(lbl("Display a one-time QR invitation here, then scan it from the Android app. Both devices need a reachable local network connection.", "muted", True))
            box=card()
            box.append(lbl("This computer", "card-title"))
            box.append(lbl(f"{local_ip()}  ·  Continuity TCP 59213", "muted"))
            copy=Gtk.Button(label="Copy computer IP"); copy.add_css_class("secondary")
            copy.connect("clicked", lambda _b: self.copy_text(local_ip()))
            box.append(copy)
            qr=Gtk.Button(label="Show one-time pairing QR"); qr.add_css_class("primary")
            qr.connect("clicked", self.show_pairing_qr)
            box.append(qr)
            box.append(lbl("Start the background service first. The invitation expires after 10 minutes and can only be used once.","small",True))
            page.append(box)
            test=card(); test.append(lbl("Test a phone/device address", "card-title"))
            self.host_entry=Gtk.Entry(); self.host_entry.set_placeholder_text("Example: 192.168.1.25"); self.host_entry.add_css_class("entry")
            test.append(self.host_entry)
            row=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=8)
            check=Gtk.Button(label="Test connection"); check.add_css_class("primary"); check.connect("clicked",self.test_remote)
            row.append(check)
            self.remote_result=lbl("Enter the IP address of the phone or another LWOS computer.","muted",True); row.append(self.remote_result)
            test.append(row); page.append(test)
            page.append(lbl("Note: a successful TCP test only confirms that the remote continuity port accepts connections. It does not complete pairing.", "small", True))

        elif key == "build":
            page.append(lbl("Build & Install", "card-title"))
            page.append(lbl("Build the Android APK on this Linux computer, install it on an authorised USB-connected phone, or export the APK for manual installation.", "muted", True))
            project = card()
            project.append(lbl("Android project", "card-title"))
            project.append(lbl(str(ANDROID_PROJECT), "muted", True))
            project.append(lbl("The installer keeps a buildable copy of the Android source and Gradle wrapper here.", "small", True))
            page.append(project)
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
            self.build_btn = Gtk.Button(label="Build debug APK"); self.build_btn.add_css_class("primary")
            self.build_btn.connect("clicked", self.build_apk)
            self.build_install_btn = Gtk.Button(label="Build & install via ADB"); self.build_install_btn.add_css_class("secondary")
            self.build_install_btn.connect("clicked", self.build_and_install)
            actions.append(self.build_btn); actions.append(self.build_install_btn); page.append(actions)
            actions2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
            self.export_btn = Gtk.Button(label="Export latest APK"); self.export_btn.add_css_class("secondary")
            self.export_btn.connect("clicked", self.export_apk)
            self.adb_refresh_btn = Gtk.Button(label="Refresh ADB devices"); self.adb_refresh_btn.add_css_class("secondary")
            self.adb_refresh_btn.connect("clicked", lambda _b: self.refresh_adb())
            actions2.append(self.export_btn); actions2.append(self.adb_refresh_btn); page.append(actions2)
            c = card(); c.append(lbl("ADB device status", "card-title"))
            self.adb_status = lbl("Checking ADB…", "muted", True); c.append(self.adb_status); page.append(c)
            c = card(); c.append(lbl("Build output", "card-title"))
            self.build_status = lbl("Ready. Choose Build debug APK or Build & install via ADB.", "muted", True); c.append(self.build_status)
            self.build_buffer = Gtk.TextBuffer()
            view = Gtk.TextView(buffer=self.build_buffer); view.set_editable(False); view.set_cursor_visible(False); view.set_monospace(True); view.add_css_class("log-view"); view.set_size_request(-1,240); c.append(view)
            page.append(c)
            self.refresh_adb()
        elif key == "diagnostics":
            page.append(lbl("Connection diagnostics", "card-title"))
            page.append(lbl("Live local port checks and the daemon's recent output.", "muted"))
            self.diag_rows={}
            for name,port in PORTS.items():
                row=card(); row.append(lbl(name,"card-title")); row.append(lbl(f"127.0.0.1:{port}","muted"))
                status=lbl("Checking…","warn"); row.append(status); self.diag_rows[name]=status
                page.append(row)
            logbox=card(); logbox.append(lbl("Recent daemon log", "card-title"))
            self.log_buffer=Gtk.TextBuffer()
            view=Gtk.TextView(buffer=self.log_buffer); view.set_editable(False); view.set_cursor_visible(False); view.set_monospace(True); view.add_css_class("log-view")
            view.set_size_request(-1,220)
            logbox.append(view)
            refresh=Gtk.Button(label="Refresh log"); refresh.add_css_class("secondary"); refresh.connect("clicked",lambda _b:self.read_log())
            logbox.append(refresh); page.append(logbox)

        else:
            page.append(lbl("Settings", "card-title"))
            box=card()
            box.append(lbl("LWOS Aurora", "card-title"))
            box.append(lbl("Dark interface · GTK 4 · XFCE-friendly · no GNOME Shell dependency.", "muted", True))
            box.append(lbl("The daemon remains a separate background process. Closing this window does not stop it; use Stop service when you want to shut it down.", "muted", True))
            page.append(box)
            deps=card(); deps.append(lbl("Optional components", "card-title"))
            deps.append(lbl("mDNS discovery requires python3-zeroconf. Bluetooth requires BlueZ and a compatible PyBluez installation. Second Screen requires ffmpeg and an X11 display. These components can be unavailable without preventing the main LAN control service from starting.", "muted", True))
            page.append(deps)
        return scroller

    def show_page(self, key):
        self.page=key; self.stack.set_visible_child_name(key)
        self.heading.set_text({"overview":"Overview","devices":"Devices","build":"Build & Install","diagnostics":"Diagnostics","settings":"Settings"}[key])
        for name,btn in self.nav.items():
            btn.set_css_classes(["nav-button","active"] if name==key else ["nav-button"])

    def append_build_output(self, text):
        if not hasattr(self, "build_buffer"):
            return
        end = self.build_buffer.get_end_iter()
        self.build_buffer.insert(end, text)
        self.build_buffer.insert(self.build_buffer.get_end_iter(), "\n")
        return False

    def set_build_status(self, text):
        if hasattr(self, "build_status"):
            self.build_status.set_text(text)
        return False

    def set_build_buttons(self, enabled):
        if hasattr(self, "build_btn"):
            self.build_btn.set_sensitive(enabled)
            self.build_install_btn.set_sensitive(enabled)
        return False

    def run_build(self, install_after=False):
        if not (ANDROID_PROJECT / "gradlew").is_file():
            self.build_status.set_text("Android project or Gradle wrapper is missing. Re-run desktop/install.sh from the full project folder.")
            return
        if not (ANDROID_PROJECT / "local.properties").exists() and not os.environ.get("ANDROID_HOME") and not os.environ.get("ANDROID_SDK_ROOT"):
            self.build_status.set_text("Android SDK not detected. Install Android SDK and set ANDROID_HOME or ANDROID_SDK_ROOT first.")
            return
        self.set_build_buttons(False)
        self.build_status.set_text("Building debug APK… this can take several minutes on the first run.")
        self.build_buffer.set_text("")
        def worker():
            try:
                cmd = [str(ANDROID_PROJECT / "gradlew"), "assembleDebug", "--no-daemon"]
                self.append_build_output("$ " + " ".join(cmd))
                result = subprocess.run(cmd, cwd=ANDROID_PROJECT, text=True, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, timeout=1800)
                GLib.idle_add(self.append_build_output, result.stdout[-24000:])
                if result.returncode != 0 or not APK_DEBUG.is_file():
                    GLib.idle_add(self.set_build_status, "Build failed. Read the output below; check SDK, internet access and Gradle errors.")
                    return
                GLib.idle_add(self.set_build_status, f"Build successful: {APK_DEBUG}")
                if install_after:
                    adb = shutil.which("adb")
                    if not adb:
                        GLib.idle_add(self.set_build_status, "APK built, but ADB is not installed. Install android-tools-adb, then retry installation.")
                        return
                    devices = subprocess.run([adb, "devices"], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15).stdout
                    authorised = [line.split()[0] for line in devices.splitlines()[1:] if len(line.split()) >= 2 and line.split()[1] == "device"]
                    if not authorised:
                        GLib.idle_add(self.set_build_status, "APK built, but no authorised ADB device is connected. Connect USB, enable USB debugging and approve the computer prompt.")
                        GLib.idle_add(self.append_build_output, devices)
                        return
                    install = subprocess.run([adb, "install", "-r", str(APK_DEBUG)], text=True, stdout=subprocess.PIPE,
                                             stderr=subprocess.STDOUT, timeout=180)
                    GLib.idle_add(self.append_build_output, install.stdout)
                    if install.returncode == 0:
                        GLib.idle_add(self.set_build_status, f"APK built and installed on {authorised[0]}.")
                    else:
                        GLib.idle_add(self.set_build_status, "APK built, but ADB installation failed. See output.")
            except subprocess.TimeoutExpired:
                GLib.idle_add(self.set_build_status, "Build timed out after 30 minutes.")
            except Exception as exc:
                GLib.idle_add(self.set_build_status, f"Build/install error: {exc}")
            finally:
                GLib.idle_add(self.set_build_buttons, True)
        threading.Thread(target=worker, daemon=True).start()

    def build_apk(self, *_):
        self.run_build(install_after=False)

    def build_and_install(self, *_):
        self.run_build(install_after=True)

    def refresh_adb(self, *_):
        if not hasattr(self, "adb_status"):
            return
        adb = shutil.which("adb")
        if not adb:
            self.adb_status.set_text("ADB not installed. Install it with: sudo apt install android-tools-adb")
            return
        try:
            output = subprocess.run([adb, "devices"], text=True, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, timeout=10).stdout
            rows = [line.strip() for line in output.splitlines()[1:] if line.strip()]
            authorised = [line.split()[0] for line in rows if len(line.split()) >= 2 and line.split()[1] == "device"]
            unauthorized = [line.split()[0] for line in rows if "unauthorized" in line]
            if authorised:
                self.adb_status.set_text("Authorised device(s): " + ", ".join(authorised))
            elif unauthorized:
                self.adb_status.set_text("Phone detected but not authorised. Unlock it and approve the USB debugging prompt.")
            else:
                self.adb_status.set_text("No ADB phone detected. Connect USB, enable optional USB debugging and approve this computer.")
        except Exception as exc:
            self.adb_status.set_text(f"ADB check failed: {exc}")

    def export_apk(self, *_):
        if not APK_DEBUG.is_file():
            self.build_status.set_text("No APK found yet. Build the debug APK first.")
            return
        destination_dir = Path.home() / "Downloads"
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = destination_dir / "LWOS-Connect-debug.apk"
        try:
            shutil.copy2(APK_DEBUG, destination)
            self.build_status.set_text(f"APK exported to {destination}")
            self.append_build_output(f"Exported APK: {destination}")
        except Exception as exc:
            self.build_status.set_text(f"Could not export APK: {exc}")

    def show_pairing_qr(self, *_):
        helper = HERE / "pairing_qr.py"
        if not helper.exists():
            self.remote_result.set_text("Pairing QR viewer is missing from the desktop installation.") if hasattr(self, "remote_result") else None
            return
        try:
            subprocess.Popen([sys.executable, str(helper)], cwd=str(HERE), start_new_session=True)
        except Exception as exc:
            self.service_note.set_text(f"Could not open pairing QR: {exc}")

    def start_service(self, *_):
        if any(port_open(p) for p in PORTS.values()):
            self.service_note.set_text("At least one daemon port is already active. Checking the service rather than starting a duplicate.")
            self.refresh(); return
        if not DAEMON.exists():
            self.service_note.set_text(f"Daemon file not found: {DAEMON}")
            return
        STATE.mkdir(parents=True,exist_ok=True)
        log_handle=open(LOG,"a",encoding="utf-8")
        try:
            self.process=subprocess.Popen(
                [sys.executable,str(DAEMON)], cwd=str(HERE),
                stdin=subprocess.DEVNULL, stdout=log_handle, stderr=subprocess.STDOUT,
                start_new_session=True, close_fds=True
            )
            log_handle.close()
            self.service_note.set_text(f"Service launched (PID {self.process.pid}). Waiting for ports…")
        except Exception as exc:
            log_handle.close()
            self.service_note.set_text(f"Could not start service: {exc}")
        self.refresh()

    def stop_service(self, *_):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.service_note.set_text("Stop requested. Waiting for service to exit…")
        else:
            self.service_note.set_text("This window did not launch the active service. Stop it from the terminal or service manager that started it.")
        self.refresh()

    def refresh(self):
        states={name:port_open(port) for name,port in PORTS.items()}
        active=states["Continuity"]
        if hasattr(self,"overall"):
            self.overall.set_text("●  Service online" if active else "○  Service offline")
        if hasattr(self,"service_value"):
            self.service_value.set_text("Running" if active else "Stopped")
            self.service_value.remove_css_class("good"); self.service_value.remove_css_class("bad")
            self.service_value.add_css_class("good" if active else "bad")
            if self.process and self.process.poll() is not None:
                self.service_note.set_text(f"Daemon exited with code {self.process.returncode}. Open Diagnostics for its log.")
            self.start_btn.set_sensitive(not active)
            self.stop_btn.set_sensitive(active and self.process is not None and self.process.poll() is None)
        for name,ok in states.items():
            value="Listening" if ok else "Not listening"
            if name in getattr(self,"port_rows",{}):
                w=self.port_rows[name]; w.set_text("●  "+value); w.remove_css_class("good"); w.remove_css_class("bad"); w.add_css_class("good" if ok else "bad")
            if name in getattr(self,"diag_rows",{}):
                w=self.diag_rows[name]; w.set_text("●  "+value); w.remove_css_class("good"); w.remove_css_class("bad"); w.add_css_class("good" if ok else "bad")
        if hasattr(self,"ip_value"): self.ip_value.set_text(local_ip())
        self.read_log()
        return True

    def read_log(self):
        if not hasattr(self,"log_buffer"): return
        try:
            content=LOG.read_text(encoding="utf-8",errors="replace")[-12000:]
        except OSError:
            content="No daemon log yet. Start the service to create one."
        self.log_buffer.set_text(content)

    def copy_text(self,text):
        display=Gdk.Display.get_default()
        if display:
            display.get_clipboard().set(text)

    def test_remote(self,*_):
        host=self.host_entry.get_text().strip()
        if not host:
            self.remote_result.set_text("Enter an IP address first."); return
        ok=port_open(59213,host,1.2)
        self.remote_result.set_text("TCP port 59213 is reachable." if ok else "Cannot reach TCP port 59213. Check the IP, Wi-Fi and firewall.")
        self.remote_result.remove_css_class("good"); self.remote_result.remove_css_class("bad")
        self.remote_result.add_css_class("good" if ok else "bad")

class ConnectApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
    def do_activate(self):
        display=Gdk.Display.get_default()
        provider=Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(display,provider,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        window=self.props.active_window or ConnectWindow(self)
        window.present()

if __name__=="__main__":
    raise SystemExit(ConnectApp().run())
