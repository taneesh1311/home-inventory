# Backups and moving

## Automatic backups

The hub makes a backup every day and keeps the newest 14. Each backup is a ZIP holding the database and every document.

- **Windows and Mac app:** the `Backups` folder inside your inventory folder.
- **NAS and Docker:** `/data/backups`, or wherever `INVENTORY_BACKUPS` points.

**Copy backups somewhere else now and then**: another drive, a USB stick or cloud storage. A backup on the same disk won't help if that disk fails.

## Restoring

**Windows and Mac app:** from the tray or menu bar choose **Set up again or restore a backup…**, then **Restore a backup**. Pick the backup ZIP and an empty folder; every file is checked before the inventory opens. On a new computer, choose **Restore a backup** on the first setup screen.

**NAS and Docker:** see *Backups and restoring* in the installation guide on GitHub.

## Moving to a new computer

- **Windows or Mac to Windows or Mac:** install the app on the new computer and choose **Restore a backup** with the newest backup ZIP. Or copy the whole inventory folder across and choose it in setup.
- **Different kind** (e.g. the app to a NAS): restore the newest backup on the new hub, then upload your logo again on the Branding page.
