# Troubleshooting

## Installing

### Windows: "Windows protected your PC"
Test builds aren't code-signed yet, so SmartScreen doesn't recognise them. Click **More info**, check the app is *YourInventory-Setup*, then **Run anyway**. Signed releases won't show this.

### Windows: the browser blocks the download
Edge: **…** next to the download → **Keep** → **Show more → Keep anyway**. Chrome: **Keep** (or open the downloads list and choose **Download suspicious file**).

### Mac: "YourInventory" Not Opened / Apple could not verify it
Click **Done**, then **System Settings → Privacy & Security → Open Anyway** and enter your password. Only needed once per version. See [Install on a Mac](install-mac.md#3-first-open-apple-could-not-verify).

### Mac: "YourInventory is damaged and can't be opened"
This means macOS has quarantined a copy that didn't come straight from the disk image. Delete it from Applications, download the `.dmg` again, and drag the app across from the disk image. If it persists, open **Terminal** and run `xattr -dr com.apple.quarantine /Applications/YourInventory.app`, then open it again.

### Android: "Unknown apps" or "Unsafe app blocked"
See [Install on Android](install-android.md#2-install-it): allow your browser or Files app to install apps, and in Play Protect choose **More details → Install anyway**.

### Android: "App not installed" / "package conflicts"
The installed app was signed by a different test build. Uninstall YourInventory from the phone, then install the new APK and pair again.

## The app on the computer

### Where did the window go?
Closing it hides it; the hub keeps running. Windows: the **system tray** (^ next to the clock). Mac: the **menu bar**. Click **Open YourInventory**. Opening the app from the Start menu or Applications again also brings it back.

### "Your inventory folder is missing"
The folder was moved, renamed, or is on a drive that isn't connected. Reconnect the drive and start YourInventory again. Otherwise, after the message the setup opens: in step 4 choose the folder's new place, or use **Restore a backup**.

### It doesn't start at all
Details are in the log file: Windows `%APPDATA%\HomeInventory\app.log`, Mac `~/Library/Application Support/HomeInventory/app.log`. Include it if you ask for help.

## Phones

### The phone can't find the hub
Work down this list:
1. Is **Let phones connect** on? (Phone button in the app → Phones and devices.)
2. Is the hub computer on and awake, with YourInventory running (tray or menu bar icon)?
3. Is the phone on the **same Wi-Fi**, not mobile data or a **guest** network? Some routers keep devices apart ("AP/client isolation"); turn that off for your home network.
4. Scan the QR code on Phones and devices instead, or type the address it shows under **Type an address instead**.

### Phones can't connect to a Windows hub
Windows Defender Firewall is blocking it, usually because the prompt was dismissed or the network is set to *Public*.
- **Settings → Network & internet → Wi-Fi (or Ethernet) → your network → Network profile type: Private.**
- Then **Start → "Allow an app through Windows Firewall" → Change settings**, find **YourInventory**, tick **Private**, click **OK**. If it isn't listed: **Allow another app… → Browse…** → `C:\Users\<you>\AppData\Local\Programs\YourInventory\YourInventory.exe`.
- Other security software (Norton, McAfee, Bitdefender) has its own firewall: allow YourInventory there too.

### Phones can't connect to a Mac hub
**System Settings → Privacy & Security → Local Network → YourInventory** must be on. Also check **System Settings → Network → Firewall → Options**: YourInventory should be *Allow incoming connections*.

### iPhone app can't see the hub
**Settings → Privacy & Security → Local Network → YourInventory** must be on.

### The phone worked yesterday, not today
The hub went to sleep or got a new address from the router. Wake the hub; the app finds it again on the Wi-Fi by itself. To stop sleeps, use **Keep this computer awake** in the tray or menu bar. Meanwhile, the app's **saved copy** still lets you look things up.

### The camera won't scan stickers
Allow the camera for YourInventory in the phone's settings. In a web browser (not the app), phones only allow the camera on secure pages: use the app, or type the sticker's number into search.

## Data

### A photo of a receipt wasn't read
Text in photos needs OCR on the hub. The NAS/Docker hub includes it. On Windows, install [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki); on a Mac run `brew install tesseract`. Restart YourInventory and upload the photo again. PDFs with real text are always read.

### I forgot my password
On a Windows or Mac hub, the window on that computer is always signed in as the owner: open **People** there and set a new password. Otherwise ask an admin to reset it on the People page.
