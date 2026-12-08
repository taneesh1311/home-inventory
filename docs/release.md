# Releasing YourInventory

## What a release contains

Pushing a tag `vX.Y.Z` (or `vX.Y.Z-rc.N` for a test build) runs four workflows, which all attach their files to the same GitHub release:

| Workflow | Builds | Attached as |
|---|---|---|
| `windows.yml` | Inno Setup installer, then installs it, smoke-tests the hub, upgrades in place and uninstalls | `YourInventory-Setup-X.Y.Z.exe` |
| `mac.yml` | PyInstaller app in a disk image, Apple Silicon and Intel, smoke-tested | `YourInventory-X.Y.Z-arm64.dmg`, `-x86_64.dmg` |
| `android.yml` | Capacitor app, checked with `aapt`/`apksigner` | `YourInventory-X.Y.Z.apk` |
| `docker.yml` | Hub container for amd64 and arm64 | `ghcr.io/taneesh1311/home-inventory:X.Y.Z` (stable tags also `:X.Y` and `:latest`) |

A tag with a `-` (e.g. `v1.3.0-rc.1`) is published as a **pre-release**: it doesn't become `latest`, the desktop app's update notice ignores it, and Docker doesn't move `:latest`.

## Cutting a release

1. Set the version in `inventory_hub/__init__.py`, `desktop/installer.iss` and `desktop/version.txt` (the Android version comes from the tag).
2. Merge to `main` with tests green.
3. Create the release with notes first (so the workflows add files to it rather than creating a bare one), then push the tag:
   ```sh
   git tag v1.3.0-rc.1 && git push origin v1.3.0-rc.1
   ```
4. When all four workflows are green, check the release has five files.
5. Run the [test checklist](testing/release-checklist.md) before promoting a release candidate to a stable tag.

## Signing (needed for a true public launch)

Without these, builds work but each platform shows a one-off warning (documented in the user guide). Add them as repository secrets (**Settings → Secrets and variables → Actions**); the workflows pick them up automatically.

| Platform | What to buy / set up | Secrets |
|---|---|---|
| **Mac** | Apple Developer Program (about £79/year). Create a *Developer ID Application* certificate and an app-specific password. | `MAC_CERT_P12` (base64 .p12), `MAC_CERT_PASSWORD`, `MAC_SIGN_IDENTITY`, `APPLE_ID`, `APPLE_TEAM_ID`, `APPLE_APP_PASSWORD` |
| **Windows** | A code-signing service, e.g. Azure Trusted Signing (about £8/month) or an OV/EV certificate. Signing step still to be added to `windows.yml`. | to be decided with the service |
| **Android** | Free: a release key you generate once and **must keep forever** (every update has to be signed with it). For Google Play, a developer account (US$25 once). | `ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS` |

Make the Android key on your own computer and store the file and password in a password manager:

```sh
keytool -genkeypair -v -keystore yourinventory-release.jks -alias yourinventory \
  -keyalg RSA -keysize 4096 -validity 10000
base64 -i yourinventory-release.jks | pbcopy    # Mac: copies the value for ANDROID_KEYSTORE_B64
```

Until the Android secrets exist, CI builds a **debug-signed** APK: it installs normally, but each build may have a different key, so testers have to uninstall before installing a newer test build.

## Building locally

- Windows: `powershell -ExecutionPolicy Bypass -File desktop\build.ps1` (Python 3.13 and Inno Setup 6).
- Mac: `bash desktop/build-mac.sh` (Python 3.13).
- Android: in `mobile/`, `npm ci && npx cap sync android`, then `cd android && ./gradlew assembleDebug` (JDK 21, Android SDK).
- iPhone: see [mobile/README.md](../mobile/README.md) (Xcode, CocoaPods, TestFlight).
