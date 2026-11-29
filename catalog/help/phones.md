# Phones and other devices

## Install the app

Install **Home Inventory** on iPhone or Android. While it's in testing, ask whoever runs your hub for the TestFlight invite (iPhone) or the app file (Android). Any web browser also works.

## On your home Wi-Fi

If the hub is the **Windows or Mac app**, first allow phones: on the hub computer open **Devices** (the phone icon) and press **Let phones connect**. You'll choose a password for the owner account if it hasn't got one. Your computer may ask whether to allow network connections: choose **Allow**.

A NAS or Docker hub is always reachable on the home network.

Then, on the phone (on the same Wi-Fi):

1. Open the app. It looks for hubs on the Wi-Fi and lists yours.
2. Tap it, or press **Scan the QR code** and scan the code on the hub's Devices page, or type the address it shows.
3. Sign in with your username and password.

The app remembers your home and opens it next time. To switch between homes, use the house button at the top of the page.

## Away from home

To use the app on mobile data or at someone else's house, turn on [Away from home](away-from-home.md). Then sign in to the phone app with the household's Home Inventory Cloud account and it finds your home wherever you are.

## In a browser

Type the address shown on the Devices page, e.g. `http://192.168.1.50:8381` or `http://smith-inventory.local:8381`. On iPhone and Android you can add it to the home screen.
