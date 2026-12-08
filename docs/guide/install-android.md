# Install the YourInventory app on Android

The app finds your hub on the home Wi-Fi and opens your inventory. You need a hub running first ([Windows](install-windows.md), [Mac](install-mac.md) or [NAS](../install.md)) with **Let phones connect** turned on.

Until it's on Google Play, the app is installed from a file (an *APK*). This is safe to do with a file from the official Releases page.

## 1. Download the app on the phone

On the Android phone, open the [Releases page](https://github.com/taneesh1311/home-inventory/releases) in Chrome and tap **YourInventory-*version*.apk** under the newest release. If Chrome warns *"This type of file can harm your device"*, tap **Download anyway**.

## 2. Install it

Tap the finished download (or open **Files → Downloads** and tap the APK).

- **"For your security, your phone is not allowed to install unknown apps from this source"**: tap **Settings**, turn on **Allow from this source**, then go back and tap **Install**. You can turn it off again afterwards.
- **Google Play Protect** may say *"Unsafe app blocked"* or offer to scan the app, because test builds aren't on the Play Store yet. Tap **More details → Install anyway** (or **Scan app**, then **Install**).

## 3. Connect to your home

Make sure the phone is on the **same Wi-Fi** as the hub (not mobile data, not a guest network), then open **YourInventory**.

- If Android asks to allow finding **nearby devices** or to use the **camera**, tap **Allow**.
- Your home appears under **On this Wi-Fi**. Tap it and sign in.
- **Quicker, and stays signed in:** on the hub open **Phones and devices → Show a pairing code**, then on the phone tap **Scan the QR code** and point it at the code.
- Not listed? Tap **Type an address instead** and enter the address shown on the hub's Phones and devices page, e.g. `192.168.1.50:8381`.

The app remembers your home and opens it straight away next time. The **☰** menu has *Switch home* and *Sign out*.

**Saved copy:** once paired, the phone keeps a read-only list of every item. When the hub is off or out of reach, the app offers **Open the saved copy** so you can still look things up.

## Updating

Install the newer APK over the top the same way. If Android says *"App not installed as package conflicts with an existing package"*, the new file was signed differently (this can happen between test builds): uninstall the old app first, then install the new one and pair again.

## For family members

Each person should have their own sign-in. On the hub open **People**, add them, open their page, and under **Set up their phone** press **Show a pairing code**. It signs that phone in as them.
