# Away from home

**Away from home** lets your phone reach the hub from anywhere (on mobile data, at work, on holiday) with no VPN, no router settings and nothing extra to install. It also gives the hub a proper **HTTPS** address, which lets phone cameras scan stickers in the app and lets stickers open from any phone.

## How it works

The hub opens a secure, outgoing connection to Home Inventory Cloud (built on Cloudflare). Your phone connects to the hub's own address, e.g. `https://smith.example.app`, and the connection is passed through to your hub. The cloud keeps your account and your hub's address, **not** your inventory: items and documents stay on the hub.

## Turning it on

1. On the hub, open **Away from home** (admins: the globe icon at the top right).
2. Enter an email address and password for your Home Inventory Cloud account. A new email creates the account; an existing one signs in.
3. Choose your address name (e.g. `smith`) and press **Turn on**.
4. After a few seconds the page shows your address. Open it on your phone to check.

From then on the hub reconnects by itself after restarts and Wi-Fi drops. The hub still has to be switched on.

## On the phone

In the phone app press **Sign in** and use the Home Inventory Cloud email and password. The app lists your homes; tap one, then sign in with your own username and password on the hub. Family members can use the same cloud sign-in to find the home, then their own hub sign-in.

## Turning it off

Press **Turn off** on the Away from home page. The connection closes immediately. Turning it on again keeps the same address.

> Security: everyone still needs their own username and password on the hub, sign-in attempts are rate-limited, and things only the hub computer's own window can do (like turning phone access on or off) can't be done from outside.
