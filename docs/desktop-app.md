# Home Inventory for Windows and Mac

The desktop app is the **same Django app** as the NAS (same pages, look and behaviour), packaged so anyone can install it on a Windows 10/11 PC or a Mac (macOS 12 or newer, Apple Silicon or Intel) and run it without Docker, a NAS, an account or a password. Each household chooses its own name, logo, colour and font, and its own folder for the data.

## What the person installing it sees

1. **Windows:** they run `HomeInventory-Setup-<version>.exe`. It installs for that Windows user only (no admin prompt) into `%LOCALAPPDATA%\Programs\Home Inventory`, and adds a Start-menu entry and an optional desktop shortcut.
   **Mac:** they open `HomeInventory-<version>-arm64.dmg` (Apple Silicon) or `-x86_64.dmg` (Intel) and drag **Home Inventory** to Applications. Until builds are signed with a Developer ID, the first launch is blocked: open **System Settings → Privacy & Security** and press **Open Anyway** (once).
2. On first launch a four-step setup opens in the app window, with a live preview on the right:
   - **Name**: house or family name (e.g. "Ubery"). The app name fills in as "Ubery Inventory" and can be changed.
   - **Logo** (optional): upload a PNG, JPEG or WebP. Guidance shown: square, transparent background, **at least 512 × 512 px, 1024 × 1024 ideal**, under 8 MB, simple enough to read at 16 px. The app trims empty edges, centres it on a square and makes every icon size (16, 32, 48, 180, 192, 512 px and a `.ico`).
   - **Colour and font**: eight presets or any colour; the app builds matching light and dark themes from it and adjusts the shades so text stays readable. Eight fonts that ship with Windows (with iPhone/Mac fallbacks).
   - **Folder**: defaults to `Documents\<App name>` (the real Documents folder, even when OneDrive has moved it), changeable with Browse.
3. The app opens, already signed in. Closing the window hides it. The hub, phone connections and backups keep running. The Windows system tray or Mac menu bar icon reopens the window and provides **Quit Home Inventory** to stop the hub.

Everything from setup can be changed later on the **Branding** page (paint-palette icon in the header), which also shows the data folder and has an **Open in File Explorer** button.

The tray or menu bar also opens **Phones and devices**, shows the **Away from home** connection status and opens the inventory folder. **Start when the computer starts** launches the hub without showing a window after you sign in to Windows or macOS. Windows Setup enables it by default, with an option to skip. Mac enables it after setup once you have moved the app to Applications. **Keep this computer awake** is off by default. Windows prevents idle sleep while plugged in, and macOS prevents idle sleep while enabled. The display can still sleep. Available updates appear in the menu and in the desktop admin window, with a link to GitHub Releases.

## The household's folder

```
Documents\Ubery Inventory\
  Documents\          invoices, manuals and photos, stored by content fingerprint (named in the app)
  Thumbnails\         first-page previews
  Branding\           logo.png, icon-*.png, favicon.ico
  Backups\            inventory-<UTC time>.zip, one per day, newest 14 kept
  inventory.sqlite3   the database
  branding.json       name, colour, font, sticker link
  READ ME.txt         explains the above
  .local-key          this install's secret key (keep it with the data)
```

This is the same layout as the NAS's `/data`, with friendlier folder names (`originals` → `Documents`, `previews` → `Thumbnails`). Moving to a new PC: copy the folder, install the app, and choose that folder in setup (it keeps the existing data). The only file outside it is `%APPDATA%\HomeInventory\config.json`, which remembers where the folder is, plus `app.log` and the window's browser storage.

## How it is built

| Piece | File | What it does |
| --- | --- | --- |
| Launcher | `desktop/launcher.py` | Runs setup on first launch, starts the hub (`inventory_hub`, the same code the Docker image runs: Django under **waitress**, the document reader and nightly backups as threads) on a private `127.0.0.1` port, and opens the window with **pywebview** (Microsoft Edge WebView2, built into Windows 10/11). |
| Devices | `inventory_hub/runtime.py`, `devices` view, `templates/catalog/devices.html` | **Let phones connect** serves the same app on the home network at port 8381 and announces it (mDNS) as `<house>-inventory.local`, so the phone app finds it. Turning it on asks the owner to choose a password; the window itself never needs one. The choice is saved in `hub.json` and restored at the next start. |
| Setup wizard | `desktop/setup/index.html` | Plain HTML using the app's own `style.css`, served by a tiny local server inside the launcher before Django exists. |
| Branding | `catalog/branding.py`, `templates/catalog/branding.html` | Shared with the NAS. Reads/writes `branding.json`, makes icons from the logo, builds the colour palette, and injects it into every page. |
| Sign-in | `desktop_enter` view in `catalog/views.py` | The launcher makes a random token each launch and opens `/_desktop/enter/?t=<token>`, which signs in the household's owner account (created automatically, with no password). The NAS never accepts this, because `INVENTORY_DESKTOP` is off there. |
| Settings | `config/settings.py` | `INVENTORY_DESKTOP=1` turns on desktop mode: friendly folder names, Backups inside the data folder, People and Sign out hidden in the window (phones get them once Devices is on). |
| Packaging | `desktop/HomeInventory.spec`, `desktop/build.ps1`, `desktop/installer.iss` | PyInstaller bundles Python and everything into `dist\Home Inventory\` (about 110 MB). Inno Setup turns that into a single Setup.exe. |

Privacy: until **Devices** is turned on, the app's web server listens only on `127.0.0.1`, so other devices on the network cannot reach it. Django's host check, CSRF protection and the launch token (accepted only from this PC) stop other programs and web pages on the same PC from using it. With Devices on, the home network gets the normal sign-in page, the same as a NAS hub. Windows asks once whether to allow the app on networks: choose **Private networks** only.

## Building a release

From the repo root on Windows:

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build.ps1
```

It creates `.venv-desktop` (Python 3.13) if needed, installs `requirements-desktop.txt`, runs the test suite, builds `dist\Home Inventory\Home Inventory.exe`, and, if **Inno Setup 6** is installed, `dist\HomeInventory-Setup-<version>.exe`. Bump the version in `inventory_hub/__init__.py`, `desktop/installer.iss` and `desktop/version.txt` for each release.

For CI installers, dispatch the Windows workflow on your branch and download the installer artifact. To try it without installing, run `dist\Home Inventory\Home Inventory.exe`. For development: `.venv-desktop\Scripts\python desktop\launcher.py` (add `--browser` to use your normal browser, `--reset` to run setup again).

## The Mac app

The same launcher, spec and pages; only the packaging differs.

| | Windows | Mac |
| --- | --- | --- |
| Window | Edge WebView2 | WebKit (Safari's engine), via pywebview + PyObjC |
| App settings and log | `%APPDATA%\HomeInventory` | `~/Library/Application Support/HomeInventory` |
| Default data folder | `Documents\<App name>` | `~/Documents/<App name>` |
| Package | `Setup.exe` (Inno Setup) | `.app` in a drag-to-Applications `.dmg` |
| Build | `desktop\build.ps1` | `desktop/build-mac.sh` (on a Mac) |
| OCR for photos | Tesseract if installed | Tesseract from Homebrew (`brew install tesseract`) if installed |

**Building on the Mac mini:** install Python 3.13 (python.org installer or `brew install python@3.13`), then run `desktop/build-mac.sh`. Output: `dist/Home Inventory.app` and `dist/HomeInventory-<version>-<arch>.dmg`. GitHub Actions builds both Apple Silicon and Intel `.dmg` files on every version tag (`.github/workflows/mac.yml`).

**Signing and notarizing** (removes the Open Anyway step) uses the Apple Developer membership:
1. In Xcode → Settings → Accounts → Manage Certificates, create a **Developer ID Application** certificate.
2. Locally: `export MAC_SIGN_IDENTITY="Developer ID Application: <name> (<team id>)"`, run `xcrun notarytool store-credentials home-inventory` once (Apple ID + an app-specific password), `export MAC_NOTARY_PROFILE=home-inventory`, then `desktop/build-mac.sh`.
3. For GitHub builds, export the certificate as a `.p12` and add the repository secrets `MAC_CERT_P12` (base64 of the file), `MAC_CERT_PASSWORD`, `MAC_SIGN_IDENTITY`, `APPLE_ID`, `APPLE_TEAM_ID` and `APPLE_APP_PASSWORD`.

**macOS prompts:** turning on **Devices** may ask to allow incoming network connections and access to the local network. Allow both, or phones can't connect.

See the [Mac handoff](mac-background-hub-handoff.md) for build commands and the checks that need a Mac desktop session.

## Differences from the NAS, and known gaps

- **Reading photos of receipts (OCR)** needs Tesseract, which is not bundled yet. If it is installed in `C:\Program Files\Tesseract-OCR` the app uses it automatically. Without it, PDFs with real text still read fine and photos still get thumbnails; photo text just has to be typed. Options: bundle Tesseract in `desktop\tools\tesseract` (about 60 MB, picked up by the spec), or switch to the OCR built into Windows (`Windows.Media.Ocr`), which needs no extra download.
- **PDF thumbnails** come from pdfium (bundled) instead of Poppler. The result is the same.
- **Unsigned installer**: Windows SmartScreen will warn "Windows protected your PC" until the app is code-signed. Friends click *More info → Run anyway*. To remove the warning, sign builds with a code-signing certificate (Azure Trusted Signing is the cheapest current route).
- **One computer at a time**: SQLite is fine for one household on one PC. A cloud-synced folder (OneDrive, Dropbox) works as a live copy, but don't open the app on two PCs against the same folder at once.
- **Phones on the home Wi-Fi only**: turn on **Devices**, then use the phone app ([../mobile/README.md](../mobile/README.md)) or a browser. Away-from-home access: see [phone-and-accounts-roadmap.md](phone-and-accounts-roadmap.md).
- **Stickers**: on Windows the QR holds `HTTP://127.0.0.1:8381/<ID>`, which the in-app scanner reads but a phone camera can't open. With **Devices** on, set the **Sticker link** to the address it shows (e.g. `http://<house>-inventory.local:8381`) on the Branding page so new labels carry a working address.
- **Time zone**: dates use Europe/London, as on the NAS.
