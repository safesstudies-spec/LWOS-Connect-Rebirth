# Build & Install (Linux desktop)

LWOS Connect Desktop now includes a local Android debug-APK build workflow.

## Requirements
- Java JDK 17
- Android SDK with Android platform 34 and matching build-tools
- Network access for the first Gradle dependency download
- Optional ADB installation: `sudo apt install android-tools-adb`

On Linux Mint/Ubuntu, install Java and ADB with:

```bash
sudo apt update
sudo apt install openjdk-17-jdk android-tools-adb
```

Install Android Studio / Android command-line tools separately, accept Android SDK licences, install platform 34 and build-tools, and set `ANDROID_HOME` or `ANDROID_SDK_ROOT` to the SDK directory.

## Use
1. Run `bash desktop/install.sh` from the complete project root.
2. Open LWOS Connect → **Build & Install**.
3. Choose **Build debug APK** to compile the APK.
4. Choose **Export latest APK** to copy it to `~/Downloads/LWOS-Connect-debug.apk`.
5. Or connect an Android phone by USB, enable USB debugging in Developer options, unlock it and approve the computer's RSA authorisation prompt. Then choose **Build & install via ADB**.

ADB is optional. APK export works without a connected phone or ADB. The build action uses the project's Gradle wrapper and runs `assembleDebug`. The installer uses `adb install -r` only after detecting an authorised device and only after the user presses the explicit Build & install button.

This is a debug build, signed with Android's standard debug key. It is for development/testing, not public release distribution. Release APK signing and key management are a separate future task. Never commit signing keys or passwords to Git.
