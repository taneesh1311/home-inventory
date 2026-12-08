# Install YourInventory on a Mac

Takes about 3 minutes. Works on macOS 12 Monterey or later.

## 1. Download the right file

Open the [Releases page](https://github.com/taneesh1311/home-inventory/releases) and, under the newest release, download:

- **YourInventory-*version*-arm64.dmg** for Macs with Apple silicon (M1 and later). Check under  → **About This Mac**: *Chip: Apple M…*.
- **YourInventory-*version*-x86_64.dmg** for older Intel Macs (*Processor: Intel…*).

## 2. Install

Open the downloaded `.dmg` and drag **YourInventory** onto the **Applications** folder. Then eject the disk image (the ⏏ next to it in Finder's sidebar).

Always run it from Applications, not from the disk image: *Start when the computer starts* only works from there.

## 3. First open: "Apple could not verify…"

Test builds aren't notarised by Apple yet, so the first time you open YourInventory macOS refuses with *"YourInventory" Not Opened* or *Apple could not verify "YourInventory" is free of malware*. Click **Done** (not *Move to Bin*), then:

1. Open **System Settings → Privacy & Security**.
2. Scroll down to the message about YourInventory and click **Open Anyway**.
3. Enter your Mac password, then click **Open Anyway** again.

You only do this once. (On macOS 12 to 14 you can instead Control-click the app in Applications and choose **Open**.)

## 4. Set up your home

The setup window opens. See [First run](first-run.md).

## 5. Where to find it afterwards

YourInventory lives in the **menu bar** (top right of the screen), not the Dock, once you close its window. It keeps running so phones can connect. Click the icon for *Open*, *Phones and devices*, *Open data folder*, *Start when the computer starts* and *Quit*.

## 6. Let phones connect

Click the **phone** button in the app (or menu bar → **Phones and devices**), then **Let phones connect** and choose a password.

macOS asks **"Allow YourInventory to find devices on local networks?"**: click **Allow**. Without it phones can't find or open your inventory. If you clicked *Don't Allow*, turn it on in **System Settings → Privacy & Security → Local Network**. If macOS asks whether to accept *incoming network connections*, click **Allow** too.

Keep the Mac from sleeping while it's the hub: **System Settings → Energy** (or *Battery → Options* on a laptop) → **Prevent automatic sleeping when the display is off**. The menu bar's **Keep this computer awake** does the same while YourInventory runs.

Now install the phone app: [Android](install-android.md) · [iPhone](install-iphone.md).

## Updating

Download the newer `.dmg`, quit YourInventory from the menu bar, and drag the new app into Applications, choosing **Replace**. Your data and settings are kept.
