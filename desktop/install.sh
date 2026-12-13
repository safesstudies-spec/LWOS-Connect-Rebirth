#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="$HOME/.local/share/lwos-connect"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"

if ! python3 -c 'import gi; gi.require_version("Gtk","4.0")' >/dev/null 2>&1; then
  echo "GTK 4 Python bindings are missing."
  echo "On Linux Mint/Ubuntu run:"
  echo "  sudo apt update"
  echo "  sudo apt install python3-gi gir1.2-gtk-4.0 python3-qrcode python3-pil"
  exit 1
fi

if [[ ! -f "$PROJECT_DIR/daemon/lwos_continuity_daemon.py" ]]; then
  echo "ERROR: daemon/lwos_continuity_daemon.py was not found in the project."
  echo "Keep the desktop and daemon folders inside the same project root."
  exit 1
fi
if ! python3 -c 'import qrcode, PIL' >/dev/null 2>&1; then
  echo "QR display dependencies are missing. On Linux Mint/Ubuntu run:"
  echo "  sudo apt install python3-qrcode python3-pil"
  exit 1
fi
mkdir -p "$TARGET/desktop" "$TARGET/daemon" "$TARGET/android-project" "$BIN" "$APPS"
install -m 755 "$PROJECT_DIR/desktop/lwos_connect_desktop.py" "$TARGET/desktop/lwos_connect_desktop.py"
install -m 755 "$PROJECT_DIR/desktop/pairing_qr.py" "$TARGET/desktop/pairing_qr.py"
install -m 644 "$PROJECT_DIR/daemon/lwos_continuity_daemon.py" "$TARGET/daemon/lwos_continuity_daemon.py"

# Install the Android Gradle project separately so the desktop app can build it.
for item in app gradle gradlew gradle.properties build.gradle.kts settings.gradle.kts; do
  if [[ ! -e "$PROJECT_DIR/$item" ]]; then
    echo "ERROR: Android build input is missing: $PROJECT_DIR/$item"
    exit 1
  fi
done
rm -rf "$TARGET/android-project/app" "$TARGET/android-project/gradle"
cp -a "$PROJECT_DIR/app" "$TARGET/android-project/app"
cp -a "$PROJECT_DIR/gradle" "$TARGET/android-project/gradle"
install -m 755 "$PROJECT_DIR/gradlew" "$TARGET/android-project/gradlew"
install -m 644 "$PROJECT_DIR/gradle.properties" "$PROJECT_DIR/build.gradle.kts" "$PROJECT_DIR/settings.gradle.kts" "$TARGET/android-project/"
if [[ -f "$PROJECT_DIR/local.properties" ]]; then
  install -m 600 "$PROJECT_DIR/local.properties" "$TARGET/android-project/local.properties"
fi

cat > "$BIN/lwos-connect" <<EOF
#!/usr/bin/env bash
exec python3 "$TARGET/desktop/lwos_connect_desktop.py" "\$@"
EOF
chmod 755 "$BIN/lwos-connect"

cat > "$APPS/lwos-connect.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=LWOS Connect
Comment=Connect your phone, tablet and computer
Exec=$BIN/lwos-connect
Icon=network-workgroup
Terminal=false
Categories=Network;Utility;
StartupNotify=true
EOF

echo "LWOS Connect Desktop installed."
echo "Android project copied to: $TARGET/android-project"
echo "For local APK builds, install Android SDK (platform 34 + build-tools) and Java 17."
echo "For ADB installation, install: sudo apt install android-tools-adb"
echo "Launch it from your application menu, or run: $BIN/lwos-connect"
echo "If ~/.local/bin is not on PATH, log out and back in or run it by full path."
