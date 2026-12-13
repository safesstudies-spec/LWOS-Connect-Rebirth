# LWOS Connect Desktop — pairing-first build

Linux desktop control centre plus one-time QR pairing for the Android app.

## Install on Linux Mint / Ubuntu / LWOS Beta

Keep the `desktop/` and `daemon/` folders together in the project root, then run:

```bash
sudo apt update
sudo apt install python3-gi gir1.2-gtk-4.0 python3-qrcode python3-pil
bash desktop/install.sh
```

Open **LWOS Connect**, start the service, open **Devices**, then choose **Show one-time pairing QR**. On Android, choose **Pair with QR code** and scan the invitation.

The invitation is random, valid for 10 minutes, and consumed after one successful pairing. The Linux daemon stores trusted device IDs in `~/.local/state/lwos-connect/trusted-devices.json`; the invitation file is private to the current user. Restart the service to create a new invitation after use or expiry.

## Current limitations

- QR pairing currently supports Android phone/tablet → Linux desktop as the initiating direction.
- Both devices must be on a network where the phone can reach the computer's TCP port 59213.
- Bluetooth and USB/ADB pairing are not part of this QR pairing milestone.
- The existing message transport is still plain TCP on the local network. The one-time QR token prevents unsolicited pairing but does not replace end-to-end encryption or a cryptographic device identity. Do not expose the daemon to untrusted networks.
