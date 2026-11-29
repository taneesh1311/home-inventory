# Home Inventory

A private home inventory for your household: every appliance, gadget and tool, with its invoice, manual, warranty, service dates and value, plus small QR stickers that open the item when scanned.

Your data stays on your own computer or NAS. Nothing is sent to a cloud service, unless you turn on **Away from home**. Even then, only the connection passes through it, never your inventory.

## Features

- Add invoices as PDFs or photos. They are read automatically and turned into items.
- Items with location, groups, status, cost, serial, warranty and service reminders (calendar files).
- Linked items, documents library, dashboard with value by group, activity log.
- 20 mm QR sticker labels (Topo contour-map style) and an in-app scanner.
- Light and dark themes, phone-first layout, installable as a home-screen web app.
- **Your own branding:** house name, app name, logo, colour and font.

## How it fits together

Home Inventory is built like Home Assistant. One machine in the house runs the **hub**, which holds the database and every document. Phones, tablets and other computers connect to it, and the hub announces itself on the home network so the phone app finds it without typing addresses.

| Run the hub on | How | |
| --- | --- | --- |
| **Windows PC** | `HomeInventory-Setup-<version>.exe` from [Releases](../../releases): a normal installer with a 4-step setup. | Turn on **Devices** for phones |
| **Mac** | `HomeInventory-<version>-arm64.dmg` (Apple Silicon) or `-x86_64.dmg` (Intel) from [Releases](../../releases): drag to Applications. | Turn on **Devices** for phones |
| **NAS** (QNAP, Synology, Unraid) | One container: `ghcr.io/taneesh1311/home-inventory`, with the ready-made [`compose.yaml`](compose.yaml). | |
| **Raspberry Pi, mini PC, Linux, VM** | The same container (`amd64` and `arm64`). | |

Then on phones: the **Home Inventory app** for iPhone and Android ([`mobile/`](mobile/)), or any browser at `http://<hub>:8381`.

Step-by-step for every option: **[docs/install.md](docs/install.md)**. The hub has to stay switched on for other devices to reach it.

**Development:** Python 3.13, `pip install -r requirements.txt`, then `python -m inventory_hub` (set `INVENTORY_DATA` to a folder) or `python manage.py runserver` plus `python manage.py inventory_worker`. Tests: `python manage.py test`.

## Documentation

- [docs/user-guide.md](docs/user-guide.md): how to use the app. The same guides are built into the app under **Help** (the ? button).
- [docs/install.md](docs/install.md): installing the hub on Windows, a NAS, a Raspberry Pi, Linux or a VM.
- [docs/desktop-app.md](docs/desktop-app.md): the Windows and Mac apps: setup, data folder, how they're built, building the installers.
- [mobile/README.md](mobile/README.md): the iPhone/Android app, and putting test builds on your own phones.
- [cloud/README.md](cloud/README.md): Home Inventory Cloud, the service behind Away from home, and how to deploy it.
- [docs/phone-and-accounts-roadmap.md](docs/phone-and-accounts-roadmap.md): the plan for phone access without VPNs, iPhone/Android apps and cloud storage.

## Building the Windows installer

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build.ps1
```

Needs Python 3.13 and [Inno Setup 6](https://jrsoftware.org/isdl.php). Output: `dist\HomeInventory-Setup-<version>.exe`.

## Releasing

Bump the version in `inventory_hub/__init__.py`, `desktop/installer.iss` and `desktop/version.txt`, then push a tag such as `v1.1.0`. GitHub Actions publishes the container (`:1.1.0` and `:latest`, for Intel/AMD and ARM) and attaches the Windows installer to the release. Every push to `main` also runs the tests and publishes an `:edge` container.

## Tech

Django 5.2, SQLite, waitress, zeroconf (mDNS discovery), server-rendered templates with plain JS (no front-end build), Pillow, pypdf/pdfium, Tesseract and Poppler when available, zxing-cpp and qrcode for labels. The Windows app uses pywebview (Edge WebView2) and PyInstaller.

## Licence

Copyright © 2026. All rights reserved. The source is public to read; it is not licensed for reuse or redistribution.
