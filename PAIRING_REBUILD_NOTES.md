# LWOS Connect — QR Pairing Rebuild (Pass 1)

## Decisions
- Pairing starts with a QR invitation displayed on Linux and scanned by Android.
- ADB is optional and is not needed for Wi-Fi/LAN pairing.
- Android and Linux retain their native interfaces while sharing the same message schema and pairing rules.

## What changed

### Android
- Added a **Pair with QR code** action using ZXing's Android scanner.
- Validates the QR type, version, host, port, and token before sending anything.
- Replaced the fixed demo code with a `pairingToken` field in the shared JSON message.
- Removed Android's automatic trust of unsolicited incoming `PAIR_REQUEST` messages.
- Android stores the Linux peer only after an accepted `PAIR_RESPONSE` arrives.

### Linux
- Creates a random 256-bit one-time pairing token when the daemon starts.
- Writes a private invitation descriptor to `~/.local/state/lwos-connect/pairing-invitation.json` with mode 0600.
- Invitation expires after 10 minutes and is atomically consumed after one valid pairing.
- Rejects missing, incorrect, expired, or replayed tokens.
- Persists trusted device IDs in `~/.local/state/lwos-connect/trusted-devices.json`.
- Adds a GTK pairing QR window and a **Show one-time pairing QR** action in Devices.

## Install / test

Linux Mint / Ubuntu / LWOS Beta:

```bash
sudo apt update
sudo apt install python3-gi gir1.2-gtk-4.0 python3-qrcode python3-pil
bash desktop/install.sh
```

Start the desktop service, open Devices, display the QR, then use **Pair with QR code** in the Android app. Both devices must be on the same reachable LAN/Wi-Fi network and the Linux firewall must allow TCP 59213.

Android build:

```bash
./gradlew assembleDebug --no-daemon
```

The repository already contains a GitHub Actions workflow that builds and uploads the debug APK. Push these source changes to the repository and run the workflow to produce the APK artifact.

## Validation performed here
- Python syntax: passed for daemon and both desktop scripts.
- Installer shell syntax: passed.
- Android XML parsing: passed.
- Daemon pairing unit check: wrong token rejected; correct token accepted once; trust persisted and reloaded.
- Android Gradle build: **not completed** because this environment could not reach `services.gradle.org` to download Gradle 8.7. The Android project must still be built by GitHub Actions or an online Gradle environment.
- GTK runtime: **not tested** because GTK Python bindings are not installed in this build environment.

## Boundaries / next work
- This pass supports Android initiating a pairing with Linux over LAN/Wi-Fi only.
- Bluetooth and USB/ADB pairing, Android-to-Android initiation, token refresh without restarting the daemon, and explicit device-name approval are follow-ups.
- TCP messages are still unencrypted. The QR token prevents unsolicited pairing but is not a substitute for TLS or an authenticated cryptographic session. Keep the daemon on a trusted local network until that work is completed.


## Pass 2 — pairing reliability work

- QR invitations can be refreshed from the pairing window without restarting the daemon. The desktop writes a local refresh request; the daemon rotates the one-time token and republishes the invitation.
- The daemon now prefers the OS-selected LAN route and falls back to enumerated global IPv4 addresses, excluding loopback and link-local addresses.
- Pairing is now a staged handshake: `PAIR_REQUEST` -> `PAIR_RESPONSE` -> `PAIR_CONFIRM` -> `PAIR_COMPLETE`. Linux does not persist trust until the Android confirmation arrives; Android persists trust only after `PAIR_COMPLETE`.
- The daemon reports failed response delivery and does not save trust when the response cannot be sent.
- Linux now uses a persistent random device ID stored in `~/.local/state/lwos-connect/device-id`, rather than using the mutable hostname as its trust identity.
- Android exposes pairing progress/failure messages to the main screen.
- Added daemon unit tests for expiry, single-use tokens, confirmation replay rejection, delayed trust, and failed response delivery.

### Pass 2 validation

Run daemon pairing tests with:

```bash
python3 -m unittest discover -s daemon/tests -v
```

Python syntax checks passed for the daemon and GTK desktop scripts. Android Gradle compilation and real phone/laptop pairing still require testing on LWOS Beta; this environment did not perform a Gradle build or GTK runtime test. The transport remains unencrypted, so use only on a trusted LAN until authenticated encryption is implemented.
