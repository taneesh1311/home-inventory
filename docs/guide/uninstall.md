# Uninstalling YourInventory

Uninstalling removes the **program only**. Your inventory folder (database, documents and backups) is never deleted automatically, so you can't lose your data by uninstalling. Remove it yourself at the end if you really want everything gone.

## Windows

1. Right-click the YourInventory tray icon → **Quit YourInventory**.
2. **Settings → Apps → Installed apps**, find **YourInventory**, click **…** → **Uninstall**.

This removes the program, its Start menu and desktop shortcuts, and *start with Windows*.

To remove everything else too:
- App settings and logs: delete `%APPDATA%\HomeInventory` (paste it into File Explorer's address bar).
- **Your inventory** (only if you're sure, and after copying a backup somewhere): delete the inventory folder, by default `C:\Users\<you>\YourInventory`.

## Mac

1. Menu bar icon → **Start when the computer starts**: turn it off.
2. Menu bar icon → **Quit YourInventory**.
3. In **Applications**, drag **YourInventory** to the Bin.

To remove everything else too:
- App settings and logs: in Finder choose **Go → Go to Folder…**, enter `~/Library/Application Support/HomeInventory` and delete that folder. Also delete `~/Library/LaunchAgents/com.homeinventory.desktop.plist` if it's there.
- **Your inventory** (only if you're sure, and after copying a backup somewhere): delete the inventory folder, by default `YourInventory` in your home folder.

## Android

Long-press the YourInventory icon → **Uninstall** (or **Settings → Apps → YourInventory → Uninstall**). The phone's saved copy goes with it. On the hub, open **Phones and devices** and **Remove** the phone so its sign-in can't be reused.

## iPhone

Long-press the icon → **Remove App → Delete App**. Then remove the phone on the hub's **Phones and devices** page.

## Docker / NAS

`docker compose down` stops the hub. The data stays in its volume or folder until you delete that too (`docker volume rm <name>_inventory-data`).
