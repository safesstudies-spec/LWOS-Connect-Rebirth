#!/usr/bin/env python3
"""
lwos_continuity_daemon.py

The LWOS Desktop (CachyOS) side of LWOS Connect. Speaks the exact same
newline-delimited JSON protocol as the Android app's ContinuityServer/
ContinuityClient (see app/src/main/java/com/lwos/connect/transport/ and
model/ContinuityPacket.kt), plus a second, separate raw-binary protocol
for file transfer.

What's implemented here:
  - Continue On handoffs (prints what it received; see APP_HANDLERS to
    wire up a real app)
  - QR pairing (a random, one-time token in a locally displayed QR
    invitation; unsolicited requests are rejected)
  - Universal Clipboard: applies an incoming CLIPBOARD_SYNC to the Linux
    clipboard via xclip/xsel
  - Notification mirroring: prints incoming NOTIFICATION_MIRROR messages
  - Fast file transfer: a dedicated server on its own port that saves
    incoming files to ~/LWOSReceived/
  - Second Screen (wired, mirror mode): captures this machine's X11
    display with ffmpeg and streams H.264 to the phone over USB, via
    `adb reverse` tunneling the same way scrcpy does. See
    run_second_screen_server() and run_adb_reverse_loop() below.
  - Bluetooth transport: a third way to reach this machine (alongside
    LAN and USB/adb), for when a device isn't on the same Wi-Fi and
    isn't plugged in. Same ContinuityMessage protocol as LAN — pairing,
    clipboard, notifications, Shortcuts all work the same either way —
    just a persistent RFCOMM socket instead of a short-lived TCP one.
    See run_bluetooth_continuity_server() below. Needs PyBluez (not
    stdlib); no-ops with a warning if it isn't installed.
  - Shortcuts (Stream-Deck-style): runs an arbitrary shell command sent
    from a paired phone/tablet, e.g. a "Firefox" button that launches
    Firefox on this machine. See handle_shortcut_trigger() below —
    trust-gated the same as everything else, since this is effectively
    letting a paired device run commands here.
  - LAN auto-discovery: advertises this machine over mDNS (see
    run_mdns_advertisement) so a phone that's paired once sees it again
    automatically on the same Wi-Fi, instead of needing its IP re-typed
    in every time. Needs `zeroconf` (not stdlib); no-ops with a warning
    if it isn't installed.

What's still a stub / known simplification, worth knowing before
assuming something is broken instead of just not built yet:
  - mDNS advertising is optional and requires the `zeroconf` package.
  - Trusted device IDs persist locally, but the hostname-based device
    identity is not a cryptographic identity.
  - QR pairing uses a one-time bearer token; the TCP channel is not yet
    end-to-end encrypted, so this is not the final security design.
  - Clipboard/notifications are one-directional (phone -> PC only for
    now); PC -> phone is a natural next step using the same send_message
    helper below.
  - Nothing here sends a file FROM the PC; FileTransferClient-equivalent
    code doesn't exist yet on this side, only the receiving server.
  - Second Screen is MIRROR only (a live duplicate of this screen), not
    a true extended desktop you can drag windows onto — that needs a
    virtual X11 output configured first, which is machine-specific
    enough that it's a deliberate follow-up rather than guessed at here.
    There's also no input (touch/mouse) going back from the phone yet.
    Second Screen over Bluetooth specifically isn't built yet either —
    only the control channel (pairing/clipboard/notifications/shortcuts)
    runs over Bluetooth so far.
  - The Bluetooth transport is written against the documented PyBluez
    API but hasn't been tested against a real phone — this sandbox has
    no Bluetooth adapter. Worth a close look the first time it's tried
    against actual hardware.

Run it with:
    python3 lwos_continuity_daemon.py

Second Screen additionally needs ffmpeg and adb on this machine:
    sudo apt install ffmpeg android-tools-adb     # Linux Mint
    sudo pacman -S ffmpeg android-tools            # CachyOS
and USB debugging enabled on the phone (Settings -> About phone -> tap
"Build number" 7 times -> Developer options -> USB debugging), plus
accepting the "Allow USB debugging?" prompt that appears on the phone
the first time it's plugged into this machine.

The Bluetooth transport additionally needs PyBluez:
    sudo apt install bluetooth libbluetooth-dev && pip install --break-system-packages pybluez   # Linux Mint
    sudo pacman -S python-pybluez                                                                  # CachyOS
and this machine's Bluetooth adapter powered on and discoverable (most
desktop environments: click the Bluetooth icon -> turn it on).

LAN auto-discovery additionally needs zeroconf:
    pip install --break-system-packages zeroconf   # Linux Mint and CachyOS both
"""

import json
import os
import hmac
import secrets
import platform
import re
import shutil
import socket
import socketserver
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Optional

CONTINUITY_PORT = 59213   # must match ContinuityServer.DEFAULT_PORT on the Android side
FILE_TRANSFER_PORT = 59214  # must match FileTransferServer.DEFAULT_PORT on the Android side
SECOND_SCREEN_PORT = 59215  # must match SecondScreenActivity.SERVER_PORT on the Android side
DOWNLOAD_DIR = Path.home() / "LWOSReceived"

# Must match BluetoothContinuityConnection.SERVICE_UUID / SERVICE_NAME on the
# Android side exactly — this is the SDP service record Android's
# createRfcommSocketToServiceRecord() looks up to find the right RFCOMM
# channel on this machine, standing in for a "port number" the way LAN
# uses CONTINUITY_PORT.
BLUETOOTH_CONTROL_UUID = "8ab9a0f4-9c0b-4a1e-9c7f-6e1f9b9a1a01"
BLUETOOTH_SERVICE_NAME = "LWOSConnectControl"

# This machine's own identity on the continuity protocol. Using the
# hostname is a deliberate simplification — good enough to be stable
# across restarts on a personal LAN, not a real security identity.
LOCAL_DEVICE_NAME = platform.node() or "LWOS Desktop"
LOCAL_DEVICE_TYPE = "PC"


# --- Persistent local trust store ------------------------------------------

STATE_DIR = Path.home() / ".local" / "state" / "lwos-connect"
IDENTITY_FILE = STATE_DIR / "device-id"
TRUST_FILE = STATE_DIR / "trusted-devices.json"


def load_or_create_device_id() -> str:
    """Use a persistent random identity instead of the mutable hostname."""
    try:
        existing = IDENTITY_FILE.read_text(encoding="utf-8").strip()
        if len(existing) >= 24:
            return existing
    except OSError:
        pass
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    identity = "lwos-pc-" + secrets.token_urlsafe(24)
    tmp = IDENTITY_FILE.with_suffix(".tmp")
    tmp.write_text(identity, encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(IDENTITY_FILE)
    return identity


LOCAL_DEVICE_ID = load_or_create_device_id()
PAIRING_FILE = STATE_DIR / "pairing-invitation.json"
PAIRING_REFRESH_FILE = STATE_DIR / "pairing-refresh.request"
PAIRING_TOKEN_TTL_SECONDS = 600
PAIRING_TOKEN = secrets.token_urlsafe(32)
PAIRING_TOKEN_CREATED_AT = time.time()
PAIRING_LOCK = threading.RLock()
PAIRING_PENDING: Dict[str, dict] = {}
PAIRING_CONFIRM_TTL_SECONDS = 90

@dataclass
class TrustStore:
    trusted_device_ids: set = field(default_factory=set)

    def __post_init__(self) -> None:
        try:
            data = json.loads(TRUST_FILE.read_text(encoding="utf-8"))
            self.trusted_device_ids.update(str(x) for x in data if isinstance(x, str))
        except (OSError, ValueError, TypeError):
            pass

    def is_trusted(self, device_id: str) -> bool:
        return device_id in self.trusted_device_ids

    def trust(self, device_id: str) -> None:
        self.trusted_device_ids.add(device_id)
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = TRUST_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(self.trusted_device_ids), indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(TRUST_FILE)


trust_store = TrustStore()
known_device_names: Dict[str, str] = {}  # deviceId -> last-seen display name, for nicer logging


# --- Outbound messages ---------------------------------------------------

def send_message(host: str, port: int, message: dict, timeout: float = 4.0) -> bool:
    """
    Connects, writes one JSON line, closes — mirrors ContinuityClient.send
    on the Android side exactly, including the "one short-lived
    connection per message" design (see that file for why).
    """
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall((json.dumps(message) + "\n").encode("utf-8"))
        return True
    except OSError as e:
        print(f"[warn] Could not reach {host}:{port}: {e}")
        return False


# --- App handlers (Continue On) -------------------------------------------
# Register a function per appId that knows how to resume from stateBlob.
# Anything with no handler just gets logged, which is enough to verify
# the phone <-> PC link end-to-end before wiring up a real app.

def handle_demo_notes(state_blob: str) -> None:
    try:
        data = json.loads(state_blob)
    except json.JSONDecodeError:
        data = {"raw": state_blob}
    print(f"  -> Would open LWOS Notes (desktop) with: {data}")


APP_HANDLERS = {
    "com.lwos.demo.notes": handle_demo_notes,
}


def handle_handoff(packet: dict) -> None:
    source_id = packet.get("sourceDeviceId", "unknown")
    if not trust_store.is_trusted(source_id):
        print(f"[ignored] Handoff from untrusted device {source_id}")
        return

    app_id = packet.get("appId", "")
    app_name = packet.get("appDisplayName", app_id)
    print(f"[handoff] {app_name} from {packet.get('sourceDeviceName', source_id)}")

    handler = APP_HANDLERS.get(app_id)
    if handler:
        handler(packet.get("stateBlob", ""))
    else:
        print(f"  -> No handler registered for appId={app_id}; stateBlob={packet.get('stateBlob')}")


# --- One-time QR pairing --------------------------------------------------

def handle_pair_request(message: dict, reply: Callable[[dict], None]) -> None:
    """Validate and consume the QR token, but do not trust the phone yet.

    Trust is committed only after Android receives this response and sends
    PAIR_CONFIRM. This avoids saving a one-sided pairing when the response
    cannot be delivered.
    """
    global PAIRING_TOKEN
    device_id = str(message.get("deviceId", ""))
    device_name = str(message.get("deviceName", device_id))
    supplied_token = message.get("pairingToken", "")
    session_id = secrets.token_urlsafe(24)
    now = time.time()
    with PAIRING_LOCK:
        token_live = PAIRING_TOKEN is not None and (now - PAIRING_TOKEN_CREATED_AT) <= PAIRING_TOKEN_TTL_SECONDS
        token_matches = isinstance(supplied_token, str) and PAIRING_TOKEN is not None and hmac.compare_digest(supplied_token, PAIRING_TOKEN)
        if not device_id or not token_live or not token_matches:
            print(f"[pairing] Rejected invalid, expired, or reused invitation from {device_name} ({device_id or 'unknown'})")
            reply({"type": "PAIR_RESPONSE", "accepted": False, "reason": "Invitation is invalid, expired, or already used."})
            return
        PAIRING_TOKEN = None  # atomic single-use consumption
        PAIRING_PENDING[session_id] = {
            "deviceId": device_id, "deviceName": device_name,
            "deviceType": str(message.get("deviceType", "PHONE")),
            "expiresAt": now + PAIRING_CONFIRM_TTL_SECONDS,
        }
    PAIRING_FILE.unlink(missing_ok=True)
    response = {
        "type": "PAIR_RESPONSE", "accepted": True,
        "deviceId": LOCAL_DEVICE_ID, "deviceName": LOCAL_DEVICE_NAME,
        "deviceType": LOCAL_DEVICE_TYPE, "pairingSessionId": session_id,
    }
    delivered = reply(response)
    if delivered is False:
        with PAIRING_LOCK:
            PAIRING_PENDING.pop(session_id, None)
        print(f"[pairing] Could not deliver PAIR_RESPONSE to {device_name}; no trust was saved.")
        return
    print(f"[pairing] Invitation validated for {device_name}; waiting for PAIR_CONFIRM.")


def handle_pair_confirm(message: dict, reply: Callable[[dict], None]) -> None:
    session_id = str(message.get("pairingSessionId", ""))
    with PAIRING_LOCK:
        pending = PAIRING_PENDING.pop(session_id, None)
    if not pending or pending["expiresAt"] < time.time():
        reply({"type": "PAIR_COMPLETE", "accepted": False, "reason": "Pairing confirmation expired. Scan a fresh QR code."})
        print("[pairing] Rejected missing or expired confirmation session.")
        return
    device_id = str(message.get("deviceId", ""))
    if device_id != pending["deviceId"]:
        reply({"type": "PAIR_COMPLETE", "accepted": False, "reason": "Device identity did not match the pairing request."})
        print("[pairing] Rejected confirmation with mismatched device identity.")
        return
    trust_store.trust(device_id)
    known_device_names[device_id] = pending["deviceName"]
    reply({"type": "PAIR_COMPLETE", "accepted": True, "deviceId": LOCAL_DEVICE_ID,
           "deviceName": LOCAL_DEVICE_NAME, "deviceType": LOCAL_DEVICE_TYPE,
           "pairingSessionId": session_id})
    print(f"[pairing] Confirmed and trusted {pending['deviceName']} ({device_id}).")


def handle_pair_response(message: dict) -> None:
    if not message.get("accepted"):
        return
    device_id = message.get("deviceId", "")
    device_name = message.get("deviceName", device_id)
    trust_store.trust(device_id)
    known_device_names[device_id] = device_name
    print(f"[pairing] {device_name} ({device_id}) accepted pairing — now mutually trusted")


# --- Universal Clipboard ---------------------------------------------------

def set_system_clipboard(text: str) -> None:
    """
    Writes `text` to the Linux clipboard via xclip (preferred) or xsel,
    whichever is installed. This needs a running X11 session (or XWayland)
    — it's a no-op with a warning on a headless box or pure-Wayland
    session without a clipboard bridge, which is worth knowing before
    assuming clipboard sync "isn't working".
    """
    if shutil.which("xclip"):
        cmd = ["xclip", "-selection", "clipboard"]
    elif shutil.which("xsel"):
        cmd = ["xsel", "--clipboard", "--input"]
    else:
        print("[clipboard] Neither xclip nor xsel is installed — run: sudo apt install xclip")
        return
    try:
        subprocess.run(cmd, input=text.encode("utf-8"), check=True, timeout=3)
    except Exception as e:
        print(f"[clipboard] Could not set system clipboard: {e}")


def handle_clipboard_sync(message: dict) -> None:
    device_id = message.get("deviceId", "")
    if not trust_store.is_trusted(device_id):
        print(f"[ignored] Clipboard sync from untrusted device {device_id}")
        return
    text = message.get("clipboardText", "")
    from_name = known_device_names.get(device_id, device_id)
    preview = text if len(text) <= 60 else text[:57] + "..."
    print(f"[clipboard] From {from_name}: {preview!r}")
    set_system_clipboard(text)


# --- Notification mirroring -------------------------------------------------

def handle_notification_mirror(message: dict) -> None:
    device_id = message.get("deviceId", "")
    if not trust_store.is_trusted(device_id):
        return
    from_name = known_device_names.get(device_id, device_id)
    app_label = message.get("notifAppLabel", "Unknown app")
    title = message.get("notifTitle") or ""
    text = message.get("notifText") or ""
    summary = " — ".join(part for part in (title, text) if part)
    print(f"[notification] ({from_name}) {app_label}: {summary}")


# --- Shortcuts (Stream-Deck-style) -------------------------------------------
#
# Deliberately a free-form shell command, not a fixed menu of built-in
# actions — "customizable" was the whole point. That generality is
# exactly why this is trust-gated like everything else here: a
# shortcut is effectively letting a paired device run any command it
# wants on this machine. The trust store is the only thing standing
# between "convenient" and "a remote shell", so don't weaken that
# check without weighing what it's actually protecting.

def handle_shortcut_trigger(message: dict) -> None:
    device_id = message.get("deviceId", "")
    if not trust_store.is_trusted(device_id):
        print(f"[ignored] Shortcut trigger from untrusted device {device_id}")
        return
    label = message.get("shortcutLabel", "Shortcut")
    command = message.get("shortcutCommand", "")
    if not command:
        return
    from_name = known_device_names.get(device_id, device_id)
    print(f"[shortcut] '{label}' from {from_name}: running `{command}`")
    try:
        proc = subprocess.Popen(command, shell=True)
        # Reap in a background thread rather than ignoring the handle
        # outright — over a long-running daemon, never waiting on
        # finished shortcut processes lets them pile up as zombies.
        # We don't care about the exit code, just that something
        # eventually calls wait() on it.
        threading.Thread(target=proc.wait, daemon=True).start()
    except Exception as e:
        print(f"[shortcut] Failed to run '{label}': {e}")


# --- Continuity control channel (shared dispatch, LAN and Bluetooth) --------
#
# One dispatch point for an incoming ContinuityMessage, used by both the
# LAN handler (ContinuityHandler, below) and the Bluetooth handler
# (handle_bluetooth_connection, further down) — same protocol, same
# trust checks, same handlers either way; only how the message arrived,
# and how a reply gets sent back, differs. `reply` is only ever used by
# handle_pair_request (the one message type here that sends something
# back) — mirrors ContinuityService.handleIncomingMessage on the Android
# side, where every case receives a reply callback but only PAIR_REQUEST
# actually calls it.

def dispatch_continuity_message(message: dict, peer_label: str, reply: Callable[[dict], None]) -> None:
    msg_type = message.get("type")
    if msg_type == "HANDOFF":
        packet = message.get("packet")
        if packet:
            handle_handoff(packet)
    elif msg_type == "PAIR_REQUEST":
        handle_pair_request(message, reply)
    elif msg_type == "PAIR_CONFIRM":
        handle_pair_confirm(message, reply)
    elif msg_type == "PAIR_RESPONSE":
        handle_pair_response(message)
    elif msg_type == "CLIPBOARD_SYNC":
        handle_clipboard_sync(message)
    elif msg_type == "NOTIFICATION_MIRROR":
        handle_notification_mirror(message)
    elif msg_type == "SHORTCUT_TRIGGER":
        handle_shortcut_trigger(message)
    elif msg_type == "HEARTBEAT":
        pass  # nothing to do yet
    else:
        print(f"[info] Unhandled message type from {peer_label}: {msg_type}")


class ContinuityHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        peer = self.client_address[0]

        def reply(response: dict) -> bool:
            return send_message(peer, CONTINUITY_PORT, response)

        for raw_line in self.rfile:
            line = raw_line.decode("utf-8").strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                print(f"[warn] Dropped malformed message from {peer}: {line!r}")
                continue
            dispatch_continuity_message(message, peer, reply)


class ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


# --- File transfer (dedicated raw-binary protocol, separate port) ----------
#
# Deliberately NOT part of the JSON control channel above: switching from
# a text header to a raw binary payload mid-connection is a real
# correctness trap if you read the header with a buffered line reader —
# it reads ahead looking for the newline and can silently consume bytes
# that belong to the file right after it. read_line_raw below reads the
# header one byte at a time specifically to avoid that. See
# FileTransferServer.kt on the Android side for the same protocol and the
# same reasoning.

def read_line_raw(conn: socket.socket) -> Optional[str]:
    chunks = []
    while True:
        b = conn.recv(1)
        if not b:
            return None if not chunks else b"".join(chunks).decode("utf-8")
        if b == b"\n":
            return b"".join(chunks).decode("utf-8")
        chunks.append(b)


def handle_file_transfer_connection(conn: socket.socket, addr) -> None:
    try:
        header_line = read_line_raw(conn)
        if not header_line:
            return
        header = json.loads(header_line)
        file_name = header["fileName"]
        file_size = int(header["fileSize"])
        sender_name = header.get("senderDeviceName", addr[0])

        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        dest_path = DOWNLOAD_DIR / file_name
        # Don't clobber an existing file with the same name.
        counter = 1
        stem, suffix = os.path.splitext(file_name)
        while dest_path.exists():
            dest_path = DOWNLOAD_DIR / f"{stem} ({counter}){suffix}"
            counter += 1

        remaining = file_size
        with open(dest_path, "wb") as f:
            while remaining > 0:
                chunk = conn.recv(min(32768, remaining))
                if not chunk:
                    raise ConnectionError(f"connection closed early ({remaining} bytes missing)")
                f.write(chunk)
                remaining -= len(chunk)

        print(f"[file] Received {file_name} ({file_size} bytes) from {sender_name} -> {dest_path}")
    except Exception as e:
        print(f"[file] Transfer failed: {e}")
    finally:
        conn.close()


def run_file_transfer_server(port: int = FILE_TRANSFER_PORT) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", port))
        server.listen(5)
        print(f"LWOS file transfer server listening on 0.0.0.0:{port}")
        while True:
            conn, addr = server.accept()
            threading.Thread(target=handle_file_transfer_connection, args=(conn, addr), daemon=True).start()


# --- Second Screen (wired, mirror mode) -------------------------------------
#
# Captures this machine's real X11 display with ffmpeg (x11grab) and
# streams raw H.264 (Annex-B elementary stream, no container) straight
# out over its own socket. Deliberately a RAW byte stream with just one
# JSON header line first, same shape as the file-transfer protocol
# above and for the same reason: once the video starts, nothing should
# be re-parsing it as text.
#
# This is MIRROR, not an extended desktop: it captures whatever is
# already on screen. A true second monitor you can drag windows onto
# would mean first setting up a virtual X11 output (e.g. the
# xf86-video-dummy driver) and pointing ffmpeg at THAT instead of the
# real display — worth doing later, but it's an Xorg config change
# specific to this machine's graphics setup, not something to guess at
# from here. Swapping it in later only means changing DISPLAY below.

def detect_display_resolution(display: str) -> tuple:
    """
    Asks xrandr what the current display's real resolution is, so the
    phone decodes at the right size instead of a guessed default. Best
    effort: falls back to 1280x720 if parsing fails for any reason
    (unexpected xrandr output, no DISPLAY, headless box, etc.) rather
    than crashing the whole daemon over a cosmetic detail.
    """
    fallback = (1280, 720)
    try:
        env = dict(os.environ)
        env["DISPLAY"] = display
        output = subprocess.run(
            ["xrandr", "--current"], env=env, capture_output=True, text=True, timeout=3
        ).stdout
        # Look for the line marking the currently active mode, e.g.:
        #   "   1920x1080     60.00*+  59.94"
        match = re.search(r"(\d+)x(\d+)\s+[\d.]+\*", output)
        if match:
            return int(match.group(1)), int(match.group(2))
    except Exception as e:
        print(f"[second-screen] Could not detect resolution via xrandr, using {fallback}: {e}")
    return fallback


def handle_second_screen_connection(conn: socket.socket, display: str, framerate: int = 30) -> None:
    width, height = detect_display_resolution(display)
    header = json.dumps({"width": width, "height": height, "framerate": framerate}) + "\n"

    env = dict(os.environ)
    env["DISPLAY"] = display
    ffmpeg_cmd = [
        "ffmpeg",
        "-f", "x11grab",
        "-video_size", f"{width}x{height}",
        "-framerate", str(framerate),
        "-i", display,
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-tune", "zerolatency",
        "-profile:v", "baseline",   # widest MediaCodec hardware-decoder compatibility on Android
        "-pix_fmt", "yuv420p",
        "-g", str(framerate * 2),    # a fresh keyframe at least every 2s, so joining/recovery is fast
        "-f", "h264",
        "-",
    ]

    proc = None
    try:
        conn.sendall(header.encode("utf-8"))
        proc = subprocess.Popen(ffmpeg_cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        print(f"[second-screen] Streaming {width}x{height}@{framerate} to connected device")
        while True:
            # read1(), not read(): plain read(n) on a BufferedReader blocks
            # until it fills the full n bytes, which on a mostly-static
            # desktop (low bitrate) can sit for seconds waiting to fill the
            # buffer instead of forwarding each small chunk as it's encoded
            # — exactly the wrong behavior for "live" video. read1() returns
            # as soon as any data is available, same idea as the file
            # transfer loop but tuned for a stream instead of a known size.
            chunk = proc.stdout.read1(32768)
            if not chunk:
                break
            conn.sendall(chunk)
    except (OSError, BrokenPipeError) as e:
        print(f"[second-screen] Stream ended: {e}")
    finally:
        if proc is not None:
            proc.kill()
            proc.wait()
        conn.close()
        print("[second-screen] Disconnected")


def run_second_screen_server(port: int = SECOND_SCREEN_PORT, display: Optional[str] = None) -> None:
    display = display or os.environ.get("DISPLAY", ":0")
    if not shutil.which("ffmpeg"):
        print("[second-screen] ffmpeg not installed — Second Screen won't work. Run: sudo apt install ffmpeg")
        return

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", port))
        server.listen(5)
        print(f"LWOS Second Screen server listening on 0.0.0.0:{port} (capturing DISPLAY={display})")
        while True:
            conn, addr = server.accept()
            threading.Thread(
                target=handle_second_screen_connection, args=(conn, display), daemon=True
            ).start()


# --- adb reverse automation (the "wired" transport) --------------------------
#
# `adb reverse tcp:P tcp:P` makes the PHONE's own localhost:P forward
# over the USB cable to THIS machine's port P — so once it's set up,
# the Android app can just connect to 127.0.0.1 and actually be
# talking to this daemon, no Wi-Fi/LAN involved and no custom USB
# protocol code needed on either side. This loop (re-)applies that
# tunnel for every connected, authorized device every few seconds, so
# plugging in a cable "just works" without a manual adb command.

REVERSED_PORTS = (CONTINUITY_PORT, FILE_TRANSFER_PORT, SECOND_SCREEN_PORT)


def list_adb_device_serials() -> list:
    try:
        output = subprocess.run(
            ["adb", "devices"], capture_output=True, text=True, timeout=3
        ).stdout
    except Exception:
        return []
    serials = []
    for line in output.splitlines()[1:]:  # first line is just "List of devices attached"
        parts = line.split()
        if len(parts) == 2 and parts[1] == "device":  # "device" = connected AND authorized
            serials.append(parts[0])
    return serials


def run_adb_reverse_loop(poll_seconds: float = 3.0) -> None:
    if not shutil.which("adb"):
        print("[adb] adb not installed — wired/USB transport won't work. "
              "Run: sudo apt install android-tools-adb")
        return

    already_reversed = set()
    while True:
        serials = list_adb_device_serials()
        for serial in serials:
            if serial in already_reversed:
                continue
            ok = True
            for port in REVERSED_PORTS:
                result = subprocess.run(
                    ["adb", "-s", serial, "reverse", f"tcp:{port}", f"tcp:{port}"],
                    capture_output=True, text=True, timeout=5,
                )
                if result.returncode != 0:
                    ok = False
                    print(f"[adb] Could not set up reverse tcp:{port} for {serial}: {result.stderr.strip()}")
            if ok:
                already_reversed.add(serial)
                print(f"[adb] Wired transport ready for {serial} (ports {', '.join(map(str, REVERSED_PORTS))})")
        # Forget devices that got unplugged, so a reconnect re-applies cleanly.
        already_reversed &= set(serials)
        time.sleep(poll_seconds)


# --- Bluetooth transport (third way to connect, alongside LAN and USB) ------
#
# Unlike the LAN control channel (one short-lived connect/send/close
# socket per message), a Bluetooth RFCOMM connection is kept open once
# established — see BluetoothContinuityConnection.kt on the Android side
# for the full reasoning (SDP lookup + channel setup is real overhead,
# and Shortcuts are supposed to feel instant). So this isn't "accept a
# connection, read one message, close" like handle_file_transfer_connection;
# it's a persistent read loop, with `reply` writing straight back down
# the same socket instead of opening a new one.
#
# Needs PyBluez (not in the Python standard library) specifically for
# bluetooth.advertise_service() — registering an actual SDP record under
# BLUETOOTH_CONTROL_UUID is what makes Android's
# createRfcommSocketToServiceRecord() able to find this service at all.
# Bare socket.AF_BLUETOOTH/BTPROTO_RFCOMM (stdlib, Linux-only) can open
# an RFCOMM socket but doesn't register it with SDP, which would leave
# Android with no way to discover which channel to connect to. Same
# "optional dependency, degrade gracefully" pattern as ffmpeg/adb/xclip
# above: if PyBluez isn't installed, this transport just logs and
# no-ops rather than crashing the whole daemon.

def handle_bluetooth_connection(client_sock, address: str) -> None:
    print(f"[bluetooth] Connected: {address}")

    def reply(response: dict) -> bool:
        try:
            client_sock.send((json.dumps(response) + "\n").encode("utf-8"))
            return True
        except OSError as e:
            print(f"[bluetooth] Could not reply to {address}: {e}")
            return False

    # Manual buffer-and-split instead of makefile()/a line reader: PyBluez's
    # BluetoothSocket is a thin wrapper around the real RFCOMM file
    # descriptor and doesn't reliably support the buffered-file-object
    # protocol the LAN side gets for free from socketserver.StreamRequestHandler.
    buffer = b""
    try:
        while True:
            chunk = client_sock.recv(4096)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                raw_line, buffer = buffer.split(b"\n", 1)
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    print(f"[warn] Dropped malformed Bluetooth message from {address}: {line!r}")
                    continue
                dispatch_continuity_message(message, address, reply)
    except OSError as e:
        print(f"[bluetooth] Connection to {address} ended: {e}")
    finally:
        client_sock.close()
        print(f"[bluetooth] Disconnected: {address}")


def run_bluetooth_continuity_server() -> None:
    try:
        import bluetooth  # PyBluez — optional, see module docstring
    except ImportError:
        print("[bluetooth] PyBluez not installed — Bluetooth transport won't work. "
              "Run: sudo pacman -S python-pybluez   (CachyOS)   or:  "
              "sudo apt install bluetooth libbluetooth-dev && "
              "pip install --break-system-packages pybluez   (Linux Mint)")
        return

    try:
        server_sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
        server_sock.bind(("", bluetooth.PORT_ANY))
        server_sock.listen(1)
        channel = server_sock.getsockname()[1]
        bluetooth.advertise_service(
            server_sock,
            BLUETOOTH_SERVICE_NAME,
            service_id=BLUETOOTH_CONTROL_UUID,
            service_classes=[BLUETOOTH_CONTROL_UUID, bluetooth.SERIAL_PORT_CLASS],
            profiles=[bluetooth.SERIAL_PORT_PROFILE],
        )
    except OSError as e:
        print(f"[bluetooth] Could not start Bluetooth server — is a Bluetooth "
              f"adapter present, powered on, and discoverable? {e}")
        return

    print(f"[bluetooth] LWOS continuity server listening on RFCOMM channel {channel}, "
          f"advertised as '{BLUETOOTH_SERVICE_NAME}' ({BLUETOOTH_CONTROL_UUID})")
    while True:
        try:
            client_sock, client_info = server_sock.accept()
        except OSError as e:
            print(f"[bluetooth] Accept loop ended: {e}")
            break
        address = client_info[0] if client_info else "unknown"
        threading.Thread(
            target=handle_bluetooth_connection, args=(client_sock, address), daemon=True
        ).start()


# --- LAN auto-discovery (mDNS/Zeroconf advertising) --------------------------
#
# The Android app's LanDiscoveryManager already does continuous mDNS
# discovery AND advertises itself — two phones can already find each
# other on the same Wi-Fi automatically. What's been missing is THIS
# machine: without advertising its own _lwosconnect._tcp service here,
# a phone has no way to find the PC except by typing its IP into "Add
# device manually" every single time. This is the fix — once this is
# running, a phone that's already trusted this PC (paired once, by any
# transport) sees it again automatically the moment they're on the same
# Wi-Fi, the same way two phones already do.
#
# Needs the `zeroconf` package (not stdlib) — same optional-dependency,
# graceful-fallback pattern as PyBluez/ffmpeg above. NOTE: this specific
# function could not be run against a real `zeroconf` install in the
# sandbox this was written in (outbound package installs were blocked
# by network policy there), so double-check it against whatever
# zeroconf version actually lands on this machine — see the README demo
# steps for exactly what "it's working" should look like.

def _get_local_lan_ip() -> Optional[str]:
    """Select a usable IPv4 address, preferring the OS default-route interface.

    Avoid loopback, link-local and container-only addresses. The route probe
    is local-only (UDP connect sends no payload); interface enumeration is a
    fallback for hotspots and machines with unusual routing tables.
    """
    candidates = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("1.1.1.1", 53))
            preferred = probe.getsockname()[0]
            if preferred and not preferred.startswith(("127.", "169.254.")):
                return preferred
    except OSError:
        pass
    # Prefer the interface in the default route even when a hotspot has no
    # internet access and the UDP route probe above cannot select a source.
    try:
        route = subprocess.run(["ip", "-4", "route", "show", "default"],
                               text=True, capture_output=True, timeout=3, check=False).stdout
        default_dev = None
        for line in route.splitlines():
            parts = line.split()
            if "dev" in parts:
                default_dev = parts[parts.index("dev") + 1]
                break
        if default_dev:
            preferred_result = subprocess.run(
                ["ip", "-o", "-4", "addr", "show", "dev", default_dev, "scope", "global"],
                text=True, capture_output=True, timeout=3, check=False)
            for line in preferred_result.stdout.splitlines():
                parts = line.split()
                if "inet" in parts:
                    addr = parts[parts.index("inet") + 1].split("/", 1)[0]
                    if not addr.startswith(("127.", "169.254.")):
                        return addr
        result = subprocess.run(["ip", "-o", "-4", "addr", "show", "scope", "global"],
                                text=True, capture_output=True, timeout=3, check=False)
        for line in result.stdout.splitlines():
            parts = line.split()
            if "inet" in parts:
                addr = parts[parts.index("inet") + 1].split("/", 1)[0]
                if not addr.startswith(("127.", "169.254.")):
                    candidates.append(addr)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    # Prefer private LAN ranges and stable interface order from `ip`.
    for prefix in ("192.168.", "10.", "172."):
        for addr in candidates:
            if addr.startswith(prefix):
                return addr
    return candidates[0] if candidates else None


def refresh_pairing_invitation() -> bool:
    """Rotate the one-time token and atomically publish a fresh invitation."""
    global PAIRING_TOKEN, PAIRING_TOKEN_CREATED_AT
    with PAIRING_LOCK:
        PAIRING_TOKEN = secrets.token_urlsafe(32)
        PAIRING_TOKEN_CREATED_AT = time.time()
        PAIRING_PENDING.clear()
    write_pairing_invitation()
    return PAIRING_FILE.exists()


def watch_pairing_refresh_requests() -> None:
    """Allow the desktop QR window to request a fresh token without daemon restart."""
    while True:
        try:
            if PAIRING_REFRESH_FILE.exists():
                PAIRING_REFRESH_FILE.unlink(missing_ok=True)
                refresh_pairing_invitation()
        except OSError as exc:
            print(f"[pairing] Could not refresh invitation: {exc}")
        time.sleep(0.5)


def write_pairing_invitation() -> None:
    """Write a short-lived one-time QR payload for the Linux desktop UI."""
    ip = _get_local_lan_ip()
    if not ip:
        print("[pairing] No LAN address available; QR pairing cannot start until this computer joins a network.")
        return
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "type": "lwos-connect-pair",
        "version": 1,
        "host": ip,
        "port": CONTINUITY_PORT,
        "deviceId": LOCAL_DEVICE_ID,
        "deviceName": LOCAL_DEVICE_NAME,
        "token": PAIRING_TOKEN,
        "expiresAt": int(PAIRING_TOKEN_CREATED_AT + PAIRING_TOKEN_TTL_SECONDS),
    }
    tmp = PAIRING_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(PAIRING_FILE)
    print(f"[pairing] One-time QR invitation prepared for {LOCAL_DEVICE_NAME} at {ip}:{CONTINUITY_PORT} (valid for 10 minutes).")


def run_mdns_advertisement() -> None:
    try:
        from zeroconf import Zeroconf, ServiceInfo  # optional, see section docstring above
    except ImportError:
        print("[mdns] zeroconf not installed — this machine won't be auto-discoverable "
              "on the LAN; phones will need \"Add device manually\" with this machine's "
              "IP instead. Run: pip install --break-system-packages zeroconf")
        return

    ip = _get_local_lan_ip()
    if ip is None:
        print("[mdns] Could not determine a LAN IP to advertise (is this machine "
              "connected to a network?) — skipping LAN auto-discovery advertisement.")
        return

    # Must match LanDiscoveryManager.SERVICE_TYPE on the Android side
    # exactly (modulo the trailing "local." domain, which NsdManager
    # appends on its own and python-zeroconf expects spelled out).
    service_type = "_lwosconnect._tcp.local."
    info = ServiceInfo(
        service_type,
        f"{LOCAL_DEVICE_NAME}.{service_type}",
        addresses=[socket.inet_aton(ip)],
        port=CONTINUITY_PORT,
        # Same two TXT-record keys LanDiscoveryManager.onServiceResolved
        # reads off a resolved NsdServiceInfo — this is what lets a
        # phone recognize "this is a PC, and specifically THIS PC" before
        # it even opens a connection.
        properties={"deviceId": LOCAL_DEVICE_ID, "deviceType": LOCAL_DEVICE_TYPE},
    )

    zc = Zeroconf()
    try:
        zc.register_service(info)
    except Exception as e:  # noqa: BLE001 - zeroconf's own exception types aren't all OSError
        print(f"[mdns] Could not register the LAN advertisement: {e}")
        return

    print(f"[mdns] Advertising as '{LOCAL_DEVICE_NAME}' ({service_type}) at "
          f"{ip}:{CONTINUITY_PORT} — phones on this Wi-Fi can now auto-discover this "
          f"machine instead of needing its IP typed in manually.")
    # No explicit unregister on shutdown: this is a daemon thread that
    # lives exactly as long as the process does, same simplification as
    # the Bluetooth SDP advertisement above — when the process exits,
    # the socket closes and the mDNS record simply times out on its own.
    while True:
        time.sleep(3600)


# --- Entry point -------------------------------------------------------------

def run(port: int = CONTINUITY_PORT) -> None:
    write_pairing_invitation()
    threading.Thread(target=watch_pairing_refresh_requests, daemon=True).start()
    threading.Thread(target=run_file_transfer_server, daemon=True).start()
    threading.Thread(target=run_second_screen_server, daemon=True).start()
    threading.Thread(target=run_adb_reverse_loop, daemon=True).start()
    threading.Thread(target=run_bluetooth_continuity_server, daemon=True).start()
    threading.Thread(target=run_mdns_advertisement, daemon=True).start()

    with ThreadingTCPServer(("0.0.0.0", port), ContinuityHandler) as server:
        print(f"LWOS continuity daemon ({LOCAL_DEVICE_NAME}) listening on 0.0.0.0:{port}")
        print("Waiting for handoffs, pairing, clipboard syncs, and notifications from paired LWOS Mobile devices...")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down.")


if __name__ == "__main__":
    run()
