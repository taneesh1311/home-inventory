# Release test checklist

Run on real devices before promoting a release candidate. About 45 minutes. Tick each line; note anything odd with a screenshot.

## Windows (a PC or a fresh Windows 11 VM)

- [ ] Download `YourInventory-Setup-*.exe` from the release. SmartScreen: *More info → Run anyway* works.
- [ ] Installer shows **YourInventory**, offers *Start when Windows starts*, installs without an admin prompt.
- [ ] Setup step 1: type a house name; the app name fills in. Steps 2 and 3: logo and colour show in the preview.
- [ ] Step 4 suggests `C:\Users\<you>\YourInventory`. Choosing a OneDrive folder shows a warning that needs a tick.
- [ ] Pick a USB stick or second folder under *Also copy backups to*. **Create my inventory** opens the app with the three first steps.
- [ ] Add one item with a PDF invoice; the first steps disappear.
- [ ] Close the window: a notice says it's still running in the tray. Tray menu items all work (Open, Phones and devices, Open data folder, Quit).
- [ ] Phones and devices → **Let phones connect**: set a password; the Windows Firewall prompt appears; allow *Private*.
- [ ] Restart Windows: YourInventory starts hidden in the tray, and a phone can reach it.
- [ ] Tray → **Set up again or restore a backup…** → **Restore a backup** with a ZIP from `Backups`: opens with the same items.
- [ ] Settings → Apps → uninstall: program, shortcuts and tray icon gone; the inventory folder is still there.

## Mac (Mac mini)

- [ ] Download the `-arm64.dmg`, drag to Applications. First open is blocked; *Privacy & Security → Open Anyway* works.
- [ ] Same setup steps as Windows; folder suggested as `~/YourInventory`.
- [ ] Closing the window leaves the menu bar icon; the app isn't in the Dock while hidden.
- [ ] **Let phones connect** → macOS asks for Local Network access → Allow. A phone on the Wi-Fi finds the home by itself.
- [ ] *Start when the computer starts* on → log out and in: it's running in the menu bar.
- [ ] Restore a backup via the menu bar's **Set up again…**.
- [ ] Quit and drag to the Bin; inventory folder untouched.

## Android (spare phone)

- [ ] Download the APK in Chrome on the phone and install: *unknown apps* and Play Protect prompts behave as the guide says.
- [ ] App opens on **Your homes** with the blue YourInventory icon and name.
- [ ] Same Wi-Fi as the hub: the home appears under *On this Wi-Fi*.
- [ ] **Scan the QR code** with a pairing code from the hub: opens signed in; close and reopen the app: still signed in.
- [ ] Scan a printed sticker: opens the item.
- [ ] Quit the hub: reopen the app; **Open the saved copy** lists every item and search works.
- [ ] On the hub, Phones and devices → **Remove** the phone: the phone is signed out on its next request.
- [ ] Uninstall the app.

## Across devices

- [ ] Second computer: install, choose **Connect to that home instead**, and it opens the first computer's inventory.
- [ ] An edit on the phone appears on the computer after refresh, and the other way round.
- [ ] The hub is announced as `<house>-inventory.local`, never `yewberry-inventory.local`.
