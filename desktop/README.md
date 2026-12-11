# LWOS Connect — Linux desktop UI prototype

This is the first GTK 4 desktop interface for LWOS Connect. It targets Linux Mint/Ubuntu and XFCE-friendly environments. It does not require GNOME Shell.

## Requirements

- Python 3.10+
- GTK 4
- PyGObject (`python3-gi` and GTK 4 introspection bindings)

On Linux Mint/Ubuntu, install the system packages:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0
```

Run from the repository root:

```bash
python3 desktop/lwos_connect_desktop.py
```

## Current scope

The window is a UI prototype with Overview, Devices, Files, Notifications, Second Screen, Shortcuts and Settings pages. Empty states and sample counts are deliberate. No page currently claims that a device is connected or that a transfer has completed.

The existing `daemon/lwos_continuity_daemon.py` remains separate and unchanged. The next integration task is a small client/adapter that consumes the daemon's actual discovery and control protocol, then updates GTK models on the main thread. Avoid embedding socket and file-transfer logic directly in widget callbacks.

## Design

The desktop uses LWOS Aurora tokens: ink/navy foundation, raised slate surfaces, cyan primary actions, blue/violet supporting accents, thin outlines and restrained rounded corners. It uses a persistent navigation rail and desktop-density spacing while matching Android's naming and colour vocabulary.
