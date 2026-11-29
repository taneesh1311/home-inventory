# Labels and scanning

Every item has a small QR sticker. Scan it and the item opens: its manual, warranty, serial number and history, right there.

## Printing labels

1. Open an item.
2. Use the label buttons to get the sticker as a **PNG**, **SVG** or **PDF**.
3. Print it on sticker paper or a label printer. Labels are designed for **20 mm** stickers.

The label number printed on the sticker also works in the search box.

## Scanning

- In the app, press **Scan** and point the camera at a sticker.
- Or type the label number into the search box.

On phones, the camera scanner works when the hub is reached over **HTTPS**, which is what [Away from home](away-from-home.md) gives you. On plain home-network addresses, phones block the camera; type the number instead.

## Where stickers point (sticker link)

Each sticker holds a web address. It's set on the **Branding** page as the **Sticker link**. Choose it *before* you print a lot of labels:

- With **Away from home** on, the hub sets it to your HTTPS address (if it was empty), and stickers open from any phone camera, anywhere.
- Without it, use the address shown on the Devices page, e.g. `http://smith-inventory.local:8381`. Those stickers only open on your home Wi-Fi.

> Changing the sticker link later only affects new labels, so choose it early.
