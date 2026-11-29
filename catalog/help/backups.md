# Backups and moving

## Automatic backups

The hub makes a backup every day and keeps the newest 14. Each backup is a ZIP holding the database and every document.

- **Windows and Mac app:** the `Backups` folder inside your inventory folder.
- **NAS and Docker:** `/data/backups`, or wherever `INVENTORY_BACKUPS` points.

**Copy backups somewhere else now and then**: another drive, a USB stick or cloud storage. A backup on the same disk won't help if that disk fails.

## Restoring

Restoring puts a backup into a new, empty folder, which the hub then uses. It's a technical job for now; the steps are in the installation guide on GitHub (*Backups and restoring*).

## Moving to a new computer

- **Same kind of hub** (e.g. Windows to Windows, or Windows to Mac): copy the whole inventory folder to the new computer, install the app, and choose that folder during setup.
- **Different kind** (e.g. the app to a NAS): restore the newest backup on the new hub, then upload your logo again on the Branding page.
