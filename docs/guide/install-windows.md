# Install YourInventory on Windows

Takes about 3 minutes. You don't need administrator rights: it installs for your Windows account only.

## 1. Download

Open the [Releases page](https://github.com/taneesh1311/home-inventory/releases) and, under the newest release, click **YourInventory-Setup-*version*.exe** (for example `YourInventory-Setup-1.3.0.exe`).

If your browser says the file "isn't commonly downloaded", choose **Keep** (in Edge: **…** next to the download, then **Keep**, then **Keep anyway**).

## 2. Run the installer

Double-click the downloaded file.

**"Windows protected your PC"** (blue SmartScreen box): this appears because test builds aren't code-signed yet. Click **More info**, check that it says *YourInventory-Setup*, then click **Run anyway**.

The installer asks two things:
- **Start YourInventory when Windows starts** (recommended, ticked): keeps the hub running in the background so phones can always reach it.
- **Create a desktop shortcut** (optional).

Click **Install**, then **Finish** with *Open YourInventory now* ticked.

## 3. Set up your home

The setup window opens. It takes four short steps: your home's name, an optional logo, a colour, and where to keep your data. See [First run](first-run.md) for what each step means.

## 4. Where to find it afterwards

- **Closing the window doesn't stop it.** YourInventory keeps running in the **system tray** (the ^ arrow next to the clock) so phones can still connect. Right-click the tray icon for *Open*, *Phones and devices*, *Open data folder*, *Start when the computer starts*, and *Quit*.
- Start menu: **YourInventory**.

## 5. Let phones connect

In the app, click the **phone** button at the top (or tray menu → **Phones and devices**), then **Let phones connect**. Choose a password for your account when asked.

**Windows Defender Firewall** then asks "Allow YourInventory to communicate on these networks?". Tick **Private networks** and click **Allow**. (If you missed it, see [Troubleshooting](troubleshooting.md#phones-cant-connect-to-a-windows-hub).)

Now install the phone app: [Android](install-android.md) · [iPhone](install-iphone.md).

## Updating

Download the newer Setup file and run it. It replaces the program and keeps your data and settings. Admins see **Update available** in the tray menu when a new full release is out.
