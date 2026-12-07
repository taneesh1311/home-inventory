# Phones and other devices

## Install the app

Install **YourInventory** on your phone. Android: download the `.apk` from the [Releases page](https://github.com/taneesh1311/home-inventory/releases) on the phone and open it. iPhone: ask whoever runs your hub for the TestFlight invite. Any web browser also works.

## On your home Wi-Fi

If the hub is the **Windows or Mac app**, first allow phones: on the hub computer open **Devices** (the phone icon) and press **Let phones connect**. You'll choose a password for the owner account if it hasn't got one. Your computer may ask whether to allow network connections: choose **Allow**.

A NAS or Docker hub is always reachable on the home network.

Then, on the phone (on the same Wi-Fi):

1. On the hub, open **Phones and devices** and press **Show a pairing code**. (For someone else's phone, use **Set up their phone** on their page under People.)
2. Open the app and press **Scan the QR code**, then point it at the code. The phone signs in and stays signed in.
3. Or tap your home under **On this Wi-Fi** and sign in with your username and password, or type the address the hub shows.

When the hub is off or out of reach, the app offers **Open the saved copy**: a read-only list of every item, kept on the phone.

The app remembers your home and opens it next time. To switch between homes, use the house button at the top of the page.

## Away from home

To use the app on mobile data or at someone else's house, turn on [Away from home](away-from-home.md). Then sign in to the phone app with the household's YourInventory Cloud account and it finds your home wherever you are.

## In a browser

Type the address shown on the Devices page, e.g. `http://192.168.1.50:8381` or `http://smith-inventory.local:8381`. On iPhone and Android you can add it to the home screen.
