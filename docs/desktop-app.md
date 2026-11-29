# Home Inventory for Windows

The Windows app is the **same Django app** as the NAS (same pages, look and behaviour), packaged so anyone can install it on a Windows 10 or 11 PC and run it without Docker, a NAS, an account or a password. Each household chooses its own name, logo, colour and font, and its own folder for the data.

## What the person installing it sees

1. They run `HomeInventory-Setup-1.0.0.exe`. It installs for that Windows user only (no admin prompt) into `%LOCALAPPDATA%\Programs\Home Inventory`, and adds a Start-menu entry and an optional desktop shortcut.
2. On first launch a four-step setup opens in the app window, with a live preview on the right:
   - **Name**: house or family name (e.g. "Ubery"). The app name fills in as "Ubery Inventory" and can be changed.
   - **Logo** (optional): upload a PNG, JPEG or WebP. Guidance shown: square, transparent background, **at least 512 × 512 px, 1024 × 1024 ideal**, under 8 MB, simple enough to read at 16 px. The app trims empty edges, centres it on a square and makes every icon size (16, 32, 48, 180, 192, 512 px and a `.ico`).
   - **Colour and font**: eight presets or any colour; the app builds matching light and dark themes from it and adjusts the shades so text stays readable. Eight fonts that ship with Windows (with iPhone/Mac fallbacks).
   - **Folder**: defaults to `Documents\<App name>` (the real Documents folder, even when OneDrive has moved it), changeable with Browse.
3. The app opens, already signed in. Closing the window stops it.

Everything from setup can be changed later on the **Branding** page (paint-palette icon in the header), which also shows the data folder and has an **Open in File Explorer** button.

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

It creates `.venv-desktop` (Python 3.13) if needed, installs `requirements-desktop.txt`, runs the test suite, builds `dist\Home Inventory\Home Inventory.exe`, and, if **Inno Setup 6** is installed, `dist\HomeInventory-Setup-<version>.exe`. Bump the version in `desktop/installer.iss` and `desktop/version.txt` for each release.

To try it without installing, run `dist\Home Inventory\Home Inventory.exe`. For development: `.venv-desktop\Scripts\python desktop\launcher.py` (add `--browser` to use your normal browser, `--reset` to run setup again).

## Differences from the NAS, and known gaps

- **Reading photos of receipts (OCR)** needs Tesseract, which is not bundled yet. If it is installed in `C:\Program Files\Tesseract-OCR` the app uses it automatically. Without it, PDFs with real text still read fine and photos still get thumbnails; photo text just has to be typed. Options: bundle Tesseract in `desktop\tools\tesseract` (about 60 MB, picked up by the spec), or switch to the OCR built into Windows (`Windows.Media.Ocr`), which needs no extra download.
- **PDF thumbnails** come from pdfium (bundled) instead of Poppler. The result is the same.
- **Unsigned installer**: Windows SmartScreen will warn "Windows protected your PC" until the app is code-signed. Friends click *More info → Run anyway*. To remove the warning, sign builds with a code-signing certificate (Azure Trusted Signing is the cheapest current route).
- **One computer at a time**: SQLite is fine for one household on one PC. A cloud-synced folder (OneDrive, Dropbox) works as a live copy, but don't open the app on two PCs against the same folder at once.
- **Phones on the home Wi-Fi only**: turn on **Devices**, then use the phone app ([../mobile/README.md](../mobile/README.md)) or a browser. Away-from-home access: see [phone-and-accounts-roadmap.md](phone-and-accounts-roadmap.md).
- **Stickers**: on Windows the QR holds `HTTP://127.0.0.1:8381/<ID>`, which the in-app scanner reads but a phone camera can't open. With **Devices** on, set the **Sticker link** to the address it shows (e.g. `http://<house>-inventory.local:8381`) on the Branding page so new labels carry a working address.
- **Time zone**: dates use Europe/London, as on the NAS.
