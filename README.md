# YourInventory

A private home inventory for your household: every appliance, gadget and tool, with its invoice, manual, warranty, service dates and value, plus small QR stickers that open the item when scanned.

Your data stays on your own computer or NAS. Nothing is sent to a cloud service.

## Download

Get the newest version from **[Releases](../../releases)**:

| Device | File | Guide |
| --- | --- | --- |
| **Windows 10/11** | `YourInventory-Setup-<version>.exe` | [Install on Windows](docs/guide/install-windows.md) |
| **Mac**, Apple silicon (M1 and later) | `YourInventory-<version>-arm64.dmg` | [Install on a Mac](docs/guide/install-mac.md) |
| **Mac**, Intel | `YourInventory-<version>-x86_64.dmg` | [Install on a Mac](docs/guide/install-mac.md) |
| **Android phone** | `YourInventory-<version>.apk` | [Install on Android](docs/guide/install-android.md) |
| **iPhone** | TestFlight invite, or Safari | [iPhone](docs/guide/install-iphone.md) |
| **NAS, mini PC, Raspberry Pi, VM** | `ghcr.io/taneesh1311/home-inventory` (Docker) | [Docker install](docs/install.md#docker-nas-mini-pc-raspberry-pi-linux-vm) |

New here? Read the **[user guide](docs/guide/README.md)**: it walks through installing, the first-run setup (naming your home, where your data lives, connecting phones), backups, troubleshooting and uninstalling.

> Builds marked *Pre-release* are test builds that aren't code-signed yet. Windows, macOS and Android show a one-off warning; each guide shows what to press.

## Features

- Add invoices as PDFs or photos. They are read automatically and turned into items.
- Items with location, groups, status, cost, serial, warranty and service reminders (calendar files).
- Linked items, documents library, dashboard with value by group, activity log.
- 20 mm QR sticker labels (Topo contour-map style) and an in-app scanner.
- Light and dark themes, phone-first layout, installable as a home-screen web app.
- **Your own branding:** house name, app name, logo, colour and font.

## How it fits together

One machine in the house runs the **hub**, which holds the database and every document. Phones, tablets and other computers connect to it over the home Wi-Fi; the hub announces itself so the phone app finds it without typing addresses. The hub can be the Windows or Mac app, or a Docker container on a NAS or small server. The hub has to stay switched on for other devices to reach it.

**Development:** Python 3.13, `pip install -r requirements.txt`, then `python -m inventory_hub` (set `INVENTORY_DATA` to a folder) or `python manage.py runserver` plus `python manage.py inventory_worker`. Tests: `python manage.py test`.

## Documentation

- [docs/guide/](docs/guide/README.md): **the user guide**: install, first run, phones, backups, troubleshooting, uninstall.
- [docs/release.md](docs/release.md): how releases are built and published, and what's needed for signed public releases.
- [docs/user-guide.md](docs/user-guide.md): how to use the app. The same guides are built into the app under **Help** (the ? button).
- [docs/install.md](docs/install.md): installing the hub on Windows, a NAS, a Raspberry Pi, Linux or a VM.
- [docs/desktop-app.md](docs/desktop-app.md): the Windows and Mac apps: setup, data folder, how they're built, building the installers.
- [mobile/README.md](mobile/README.md): the iPhone/Android app, and putting test builds on your own phones.
- [cloud/README.md](cloud/README.md): YourInventory Cloud, the service behind Away from home, and how to deploy it.
- [docs/phone-and-accounts-roadmap.md](docs/phone-and-accounts-roadmap.md): the plan for phone access without VPNs, iPhone/Android apps and cloud storage.

## Building and releasing

See [docs/release.md](docs/release.md).

## Tech

Django 5.2, SQLite, waitress, zeroconf (mDNS discovery), server-rendered templates with plain JS (no front-end build), Pillow, pypdf/pdfium, Tesseract and Poppler when available, zxing-cpp and qrcode for labels. The Windows app uses pywebview (Edge WebView2) and PyInstaller.

## Licence

Copyright © 2026. All rights reserved. The source is public to read; it is not licensed for reuse or redistribution.
