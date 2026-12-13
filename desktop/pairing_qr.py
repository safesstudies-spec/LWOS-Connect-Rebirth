#!/usr/bin/env python3
"""Display the active one-time LWOS Connect pairing invitation as a QR code."""
import json
import os
import time
from pathlib import Path
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gio, GLib

STATE = Path.home() / ".local" / "state" / "lwos-connect"
INVITATION = STATE / "pairing-invitation.json"
IMAGE = STATE / "pairing-invitation.png"
REFRESH = STATE / "pairing-refresh.request"

class PairingQrApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="com.lightningweb.lwosconnect.pairingqr", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def do_activate(self):
        win = Gtk.ApplicationWindow(application=self, title="Pair a device — LWOS Connect")
        win.set_default_size(420, 520)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(20); box.set_margin_bottom(20); box.set_margin_start(20); box.set_margin_end(20)
        title = Gtk.Label(label="Scan to pair with this computer")
        title.add_css_class("title-2"); box.append(title)
        info = Gtk.Label(); info.set_wrap(True); info.set_justify(Gtk.Justification.CENTER); box.append(info)
        picture = Gtk.Picture(); picture.set_can_shrink(True); picture.set_size_request(300,300); box.append(picture)
        def render_invitation():
            try:
                import qrcode
                data = json.loads(INVITATION.read_text(encoding="utf-8"))
                if data.get("type") != "lwos-connect-pair" or data.get("version") != 1:
                    raise ValueError("Unsupported invitation format")
                remaining = int(data.get("expiresAt", 0) - time.time())
                if remaining <= 0: raise ValueError("Invitation expired. Select Refresh invitation.")
                qr_payload = json.dumps(data, separators=(",", ":"))
                qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=3)
                qr.add_data(qr_payload); qr.make(fit=True)
                qr.make_image(fill_color="#101522", back_color="#ffffff").save(IMAGE)
                os.chmod(IMAGE, 0o600)
                picture.set_filename(str(IMAGE))
                info.set_text(f"{data.get('deviceName','LWOS Computer')} · {data.get('host')}:{data.get('port')}\nInvitation expires in about {remaining // 60} minutes. One device only.")
            except Exception as exc:
                info.set_text(f"Could not create pairing QR: {exc}\n\nStart the service and ensure python3-qrcode and python3-pil are installed.")

        refresh_state = {"requested_at": 0.0}
        def request_refresh(*_):
            STATE.mkdir(parents=True, exist_ok=True)
            refresh_state["requested_at"] = time.time()
            REFRESH.touch()
            info.set_text("Requesting a fresh invitation…")
        refresh = Gtk.Button(label="Refresh one-time invitation")
        refresh.connect("clicked", request_refresh)
        box.append(refresh)
        render_invitation()
        def poll_refresh():
            requested_at = refresh_state["requested_at"]
            if requested_at and not REFRESH.exists():
                try:
                    if INVITATION.stat().st_mtime >= requested_at:
                        render_invitation()
                        refresh_state["requested_at"] = 0.0
                except OSError:
                    pass
            return True
        GLib.timeout_add_seconds(2, poll_refresh)
        box.append(Gtk.Label(label="Keep this QR private. Anyone who scans it before it expires can request pairing."))
        win.set_child(box); win.present()

if __name__ == "__main__":
    raise SystemExit(PairingQrApp().run())
