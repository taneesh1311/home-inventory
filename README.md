# Home Inventory

A private home inventory for your household: every appliance, gadget and tool, with its invoice, manual, warranty, service dates and value, plus small QR stickers that open the item when scanned.

Your data stays on your own computer or NAS. Nothing is sent to a cloud service.

## Features

- Add invoices as PDFs or photos. They are read automatically and turned into items.
- Items with location, groups, status, cost, serial, warranty and service reminders (calendar files).
- Linked items, documents library, dashboard with value by group, activity log.
- 20 mm QR sticker labels (Topo contour-map style) and an in-app scanner.
- Light and dark themes, phone-first layout, installable as a home-screen web app.
- **Your own branding:** house name, app name, logo, colour and font.

## Ways to run it

| | How | Phones |
| --- | --- | --- |
| **Windows app** | Download `HomeInventory-Setup-<version>.exe` from [Releases](../../releases), run it, follow the 4-step setup. | Not yet (see roadmap) |
| **NAS / server (Docker)** | `Dockerfile` + `compose.yaml` (web, worker, nightly backup, optional Caddy HTTPS proxy). | Yes, on your network |
| **Development** | Python 3.13: `pip install -r requirements.txt`, `python manage.py migrate`, `python manage.py runserver`, and `python manage.py inventory_worker` in a second terminal. | |

The computer or NAS that runs it holds the data, so it needs to be switched on to use the app.

## Documentation

- [docs/desktop-app.md](docs/desktop-app.md): the Windows app: setup, data folder, how it's built, building the installer.
- [docs/phone-and-accounts-roadmap.md](docs/phone-and-accounts-roadmap.md): the plan for phone access without VPNs, iPhone/Android apps and cloud storage.

## Building the Windows installer

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build.ps1
```

Needs Python 3.13 and [Inno Setup 6](https://jrsoftware.org/isdl.php). Output: `dist\HomeInventory-Setup-<version>.exe`.

## Tech

Django 5.2, SQLite, server-rendered templates with plain JS (no front-end build), Pillow, pypdf/pdfium, Tesseract and Poppler when available, zxing-cpp and qrcode for labels. The Windows app uses waitress, pywebview (Edge WebView2) and PyInstaller.

## Licence

Copyright © 2026. All rights reserved. The source is public to read; it is not licensed for reuse or redistribution.
