# First run: setting up your home

The first time YourInventory opens on a Windows PC or Mac, a short setup appears. Everything here can be changed later on the **Branding** page.

![The first setup step](../images/setup-1-welcome.png)

## Step 1: Your home's name

Type what your household is called, such as *Rose Cottage* or *The Smiths*. The app names itself after it (*Rose Cottage Inventory*); change the App name if you prefer something else. This name is what phones see on the Wi-Fi.

Two other choices on this screen:
- **Connect to that home instead:** if your inventory already runs on a NAS or another computer, this computer just opens it. Nothing is stored here. See [Using a second computer](#using-a-second-computer).
- **Restore a backup:** if you're moving computers or starting again. See [Backups and restoring](backup-and-restore.md#restore-onto-a-new-or-rebuilt-computer).

## Step 2: Logo (optional)

A square PNG, ideally 1024 × 1024 with a transparent background. It appears in the app, on phones and in the window icon. Skip it to use the standard mark.

## Step 3: Colour and font

![Choosing a colour](../images/setup-3-colour.png)

Pick one colour; the app makes matching light and dark themes from it.

## Step 4: Where your data lives

![Choosing the folder](../images/setup-4-folder.png)

Everything (the database, every invoice, photo and manual, and the daily backups) is kept together in **one folder**. The suggested place is best for most homes:

| | Suggested folder |
|---|---|
| Windows | `C:\Users\<you>\YourInventory` |
| Mac | `/Users/<you>/YourInventory` (your home folder) |

**Keep it on the computer's own disk.** The setup warns you if you pick a folder that OneDrive, iCloud Drive, Dropbox or Google Drive syncs, a USB stick, or a network drive. Sync services can copy the database half-written and corrupt it, and removable drives may not be there when the app starts.

**Also copy backups to** (recommended): choose a USB drive, a NAS folder or a cloud-synced folder. Each night's backup ZIP is copied there too, so a broken or stolen computer doesn't take your inventory with it. This is the right place for OneDrive or iCloud.

Press **Create my inventory**. The app opens on your new, empty inventory with three first steps: add an item, connect your phone, and where your data is.

![First steps in a new inventory](../images/first-steps.png)

## What's inside the folder

```
YourInventory/
  inventory.sqlite3   the database: items, groups, purchases, people
  Documents/          invoices, manuals and photos (stored by fingerprint; names are in the app)
  Thumbnails/         previews
  Branding/           your logo
  Backups/            one backup ZIP per day, the newest 14 kept
  READ ME.txt
```

Add, rename and delete things **in the app**, not in this folder. The tray or menu bar's **Open data folder** takes you straight there.

## Connecting phones

1. In the app click the **phone** button, then **Let phones connect**. Choose a password for your account.
2. Allow the network prompt (Windows: *Private networks*; Mac: *Allow* local network access).
3. Install the app: [Android](install-android.md) · [iPhone](install-iphone.md). Then scan the QR code on **Phones and devices**.

![Phones and devices](../images/devices-off.png)

## Using a second computer

On another computer, install YourInventory and choose **Connect to that home instead** on the first screen. It lists homes it finds on the Wi-Fi, or you can type the hub's address. The second computer stores nothing; it opens the hub's inventory and stays signed in.

![Connecting to an existing home](../images/setup-join.png)

## Starting again

Tray or menu bar → **Set up again or restore a backup…** quits and reopens the setup. Your current folder isn't touched; if you close the setup without finishing, YourInventory opens your existing inventory as before.
