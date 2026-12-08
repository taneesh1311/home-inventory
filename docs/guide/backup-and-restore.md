# Backups, restoring and moving to a new computer

## Automatic backups

The hub makes a backup **every day** and keeps the newest **14**. Each backup is one ZIP file (`inventory-<date>.zip`) holding the database and every document, with a fingerprint for each file so a damaged backup is caught before it's used.

| Hub | Where backups are |
|---|---|
| Windows or Mac app | `Backups` inside your inventory folder (tray/menu bar → **Open data folder**) |
| Docker / NAS | `/data/backups`, or wherever `INVENTORY_BACKUPS` points |

**A backup on the same disk won't save you if that disk fails.** Choose a second place during setup (*Also copy backups to*) and each night's backup is copied there automatically: a USB drive, a NAS share or a OneDrive/iCloud folder. Otherwise copy the newest ZIP somewhere else now and then.

Your logo and colours are not in backups: after a restore, set them again on **Branding**. Phones may need pairing again if the restored hub runs on a different computer.

## Restore onto a new or rebuilt computer

1. Install YourInventory ([Windows](install-windows.md), [Mac](install-mac.md)).
2. On the first setup screen choose **Restore a backup**.
3. **Backup file:** click **Browse…** and pick the newest `inventory-<date>.zip` (from your USB drive, NAS or cloud folder).
4. **Put the restored inventory in:** leave the suggested new folder, or choose another **empty** folder on this computer's own disk.
5. Click **Restore and open**. Every file is checked against the backup's fingerprints; if anything is damaged nothing is opened and you're asked to try an older backup.

![Restoring a backup](../images/setup-restore.png)

## Restore on a computer that's already set up

Tray or menu bar → **Set up again or restore a backup…**, then **Restore a backup** as above. The current folder is left alone, so you can go back to it by running the setup again and choosing it.

## Moving to a new computer

- **Easiest:** restore the newest backup on the new computer as above.
- **Or copy the whole folder:** quit YourInventory on the old computer (tray/menu bar → **Quit**), copy the entire inventory folder to the new one, install YourInventory there and, in setup step 4, choose the copied folder.

Then quit and uninstall it on the old computer so two hubs don't run at once.

## From the app to a NAS (or back)

On the NAS hub, restore with the command in [install.md](../install.md#backups-and-restoring), then point the container at the restored folder. Going the other way, use **Restore a backup** in the desktop setup with a ZIP from the NAS's `/data/backups`.
