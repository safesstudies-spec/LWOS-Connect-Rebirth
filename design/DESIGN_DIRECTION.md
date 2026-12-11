# LWOS Connect — Hybrid design system

**Status:** Android visual pass + first Linux desktop GTK 4 shell. Based on the uploaded project archive and its existing Kotlin app/Python daemon.

## Product character

LWOS Connect should feel like a first-party part of LightningWebOS: confident, calm, polished and practical. It connects a collection of devices into one workspace. It should not look like a clone of any one competing ecosystem.

## Hybrid design influences

- **Samsung One UI:** readable hierarchy, generous touch targets, clear grouping and simple mobile navigation.
- **macOS:** careful spacing, quiet chrome, polished surfaces and restrained motion.
- **Windows Fluent:** layered surfaces, useful desktop density, clear focus states and responsive window layouts.
- **LWOS identity:** Aurora colour accents, distinct device language and a subtle technical character.

These are design references, not pixel-copy targets. LWOS owns the final components, iconography and interaction vocabulary.

## LWOS Aurora tokens

| Token | Value | Role |
|---|---|---|
| Ink | `#101522` | Main background |
| Night | `#151D2D` | Secondary background |
| Surface | `#1D293B` | Cards and panels |
| Raised | `#26364B` | Selected/raised surfaces |
| Cyan | `#61D9E8` | Primary accent and actions |
| Blue | `#729BFF` | Supporting accent |
| Violet | `#A68BFF` | Supporting accent |
| Text | `#F3F6FC` | Primary text |
| Muted | `#A8B4C7` | Secondary text |
| Outline | `#34445C` | Borders and separators |

Use cyan for meaningful actions and focus, not every decorative element. Blue and violet are supporting accents. Keep contrast strong and avoid constant glow effects.

## Android application

### Home / Devices

- Compact LightningWeb brand header and live connection status.
- Hero card explaining the cross-device value proposition.
- Primary Add a device action.
- Quick actions for files, notifications, Second Screen and shortcuts.
- Nearby-device list with a distinct empty state.
- Activity log kept visually secondary.

### Shortcuts

- Clear page title and selected target-device card.
- Large, comfortable shortcut slots with consistent rounded surfaces.
- Empty and configured slots remain visually distinct.
- Existing `targetDeviceText`, `changeTargetButton`, `shortcutGrid` and `slotLabel` IDs are preserved.

### Device rows

- Device identity is the strongest text.
- Device type, transport and trust state are secondary metadata.
- Entire row remains a clear touch target.

### Android implementation constraints

- Existing ViewBinding IDs used by Kotlin activities/adapters are retained.
- Minimum 48dp interactive targets.
- Use bottom sheets/dialogs for focused actions; do not cram desktop-style sidebars onto phone screens.
- Tablet layouts can use wider grids and two-column content while preserving the same component language.

## Linux desktop application

The original project archive contained the Python continuity daemon but no desktop GUI. The new `desktop/lwos_connect_desktop.py` is the first GTK 4 presentation shell.

### Desktop layout

- Persistent left navigation rail: Overview, Devices, Files, Notifications, Second Screen and Shortcuts.
- Top bar with page title and explicit connection state.
- Overview hero with primary Add device action.
- Summary cards, device empty state and quick-action grid.
- Dedicated destination pages for device discovery, remote files, notification feed, Second Screen, shortcuts and settings.
- Resizable window with desktop density and keyboard-friendly GTK controls.

### Desktop implementation

- GTK 4 + PyGObject, suitable for Linux Mint/Ubuntu and XFCE sessions.
- No GNOME Shell extension or GNOME-only dependency.
- Existing Python daemon remains separate. The GTK shell currently displays deliberate empty/sample states and does not pretend to be connected to the daemon.
- Next integration step: add a tested daemon client/adapter and update GTK models on the GTK main loop. Keep socket and file-transfer operations out of widget callbacks.

## Cross-platform interaction rules

- Share naming, icon meaning, status vocabulary and colour tokens.
- Mobile uses touch-first cards, bottom sheets and compact navigation.
- Desktop uses a persistent navigation rail, menus, keyboard focus and resizable panes.
- Connection states: Discovered, Pairing, Connected, Reconnecting, Offline.
- Do not show an unavailable feature as active; explain why it is unavailable.
- Reduced-motion preference should suppress nonessential transitions.

## Current implementation boundary

This is a design and UI-shell pass. It does not rebuild the broken Second Screen, file-transfer, notification or shortcut transports. The Android networking code and Python daemon are intentionally untouched. Security hardening remains a separate planned audit, while basic safe design constraints must be respected during later feature implementation.
