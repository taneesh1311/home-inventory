# Troubleshooting

## The phone can't find the hub

- Check the phone is on the **same Wi-Fi** as the hub (not mobile data, not a guest network).
- Windows or Mac app: is it open, and is **Devices** turned on?
- Scan the QR code on the Devices page instead, or type the address it shows.
- Some routers stop devices seeing each other ("client isolation"). Turn it off for your home network, or use [Away from home](away-from-home.md).
- iPhone: **Settings › Privacy & Security › Local Network** must allow YourInventory.

## The app says the hub isn't reachable

The hub is off, asleep or offline. On a laptop or desktop hub, set it never to sleep while plugged in.

## The camera scanner won't open on my phone

Phones only allow the camera on secure (HTTPS) pages. Turn on [Away from home](away-from-home.md), or type the label number into search.

## A photo of a receipt wasn't read

Text in photos needs OCR on the hub. The NAS/Docker hub includes it. On Windows install Tesseract OCR; on a Mac run `brew install tesseract`. Then upload the photo again. PDFs with real text are always read.

## Windows says "Windows protected your PC" / macOS won't open the app

Test builds aren't signed yet. Windows: **More info › Run anyway**. Mac: **System Settings › Privacy & Security › Open Anyway**. Android: allow installing from your browser, and in Play Protect choose **More details › Install anyway**.

## Phones can't connect to a Windows computer

Windows Firewall is blocking it. Set your Wi-Fi's network profile to **Private** (Settings › Network & internet › your network), then in **Allow an app through Windows Firewall** tick **Private** for YourInventory.

## I forgot my password

Ask an admin to reset it on the People page. If you're the owner: in the Windows or Mac app, the window on the hub computer is always signed in as you, so open **People** there and set a new password.
