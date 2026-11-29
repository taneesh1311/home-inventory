# Phones, accounts and mobile apps: the plan

Status: the home-network half is built; away-from-home access and the paid plan are next.

**Built (v1.1):** the Home Assistant-style hub (`inventory_hub`) that runs inside the Windows app, in one Docker container (NAS, Raspberry Pi, Linux, VM) or from source; first-run onboarding that creates the owner account; mDNS discovery (`_home-inventory._tcp`, `<house>-inventory.local`); the Windows app's **Devices** switch; and the iPhone/Android app ([../mobile](../mobile/README.md)), which finds the hub on the Wi-Fi, by QR code or by address. See [install.md](install.md).

## Decisions so far

- The household's **computer or NAS is the hub**: it holds the database and files and has to stay on. Customers are told this up front.
- **No Tailscale, VPNs, port forwarding or router settings** for customers. Signing in must be enough.
- **iPhone and Android** apps, tested on our own devices before any store listing.
- **Paid plan later**, with documents and backups stored in S3-compatible cloud storage. Friends get it free.

## How a phone finds a computer at home, with nothing to set up

The problem: a phone on mobile data can't normally reach a computer at home. Home routers block incoming connections, and many broadband lines (CGNAT) have no public address at all.

The way round it is that **the hub dials out**. Outgoing connections always work, so the hub opens a permanent outgoing connection to a relay on the internet, and phones reach the hub through that relay. This is how Plex, Home Assistant Cloud and similar products work.

```
  iPhone / Android app                         Home Inventory Cloud (ours)
  1. sign in with email + password  ───────►   accounts, households, "which hub is whose"
  2. ◄── "your hub is https://k7f3q.hub.<our-domain>"   (stores no inventory data)
  3. open the hub through the relay
        │
        ▼
  Cloudflare edge  ◄════ outgoing tunnel, opened by the hub ════  Hub at home (Windows app or NAS)
  (HTTPS, DDoS protection)                                         database + documents stay here
```

**The relay: Cloudflare Tunnel.** It's free, we already use Cloudflare, it gives every hub a proper HTTPS certificate (so the phone camera works), and the hub needs only a small program, `cloudflared`, which we bundle inside the installer.

**What the customer does:** in the Windows app, press **Turn on phone access** and create an account (email + password). That's all. Behind the scenes:

1. The app sends the new account to **Home Inventory Cloud**, a small service we run (Cloudflare Worker + D1 database, free tier to start).
2. The cloud creates a tunnel and a hostname for that household through the Cloudflare API, and gives the hub its tunnel token.
3. The hub starts `cloudflared` with that token. It reconnects by itself after reboots and Wi-Fi drops.
4. On the phone, the person installs our app and signs in with the same email and password. The cloud says which hub belongs to them and the app connects. Family members are invited by email from the People page and get their own logins.

**One sign-in.** The cloud issues a signed token at sign-in. The hub trusts tokens signed by the cloud (it holds the cloud's public key), so people never sign in twice. The hub still checks each person's role (super admin, admin, user), which already exists for the NAS.

**If the hub is off**, the app says "Your inventory computer is offline" and shows when it was last seen.

**Security changes this needs** (the hub becomes reachable from the internet, though only through Cloudflare):
- every page requires sign-in (already true outside desktop mode);
- sign-in throttling (already built);
- Cloudflare's firewall and rate limiting in front;
- the local desktop launch token stays local-only;
- tunnel tokens are revocable from the cloud if a computer is lost.

**Stickers** carry `https://<our-domain>/i/<household>/<ID>`. The cloud redirects that to the right hub, and on phones with the app installed it opens the app directly (universal links on iPhone, app links on Android).

**What it costs us:** Cloudflare Tunnel is free, Workers/D1 have a generous free tier, and a domain is about £10 a year. No per-customer server cost until the paid storage plan.

**Alternatives considered and rejected:**
- Port forwarding / UPnP: breaks on many routers and CGNAT, and exposes the PC directly.
- Running our own relay servers: same idea as Cloudflare Tunnel, but we'd have to operate and pay for them.
- Peer-to-peer (WebRTC): complex, and still needs relay servers for many networks.
- Tailscale: needs an app and an account on every phone.

## Mobile apps: one codebase for iPhone and Android

Use **Capacitor**, which produces real native iOS and Android apps from one web codebase:
- the native **sign-in and "find my hub"** screen;
- the household's inventory pages shown from their hub (the same pages as today, so the look matches everywhere);
- native plugins for the **camera scanner**, photo picker, file downloads and push notifications later;
- branding (name, logo, colours) is fetched from the hub after sign-in, so one App Store app serves every household.

A fully native SwiftUI/Kotlin rewrite isn't needed to start; individual screens can go native later if needed.

### Testing on your own phones, no App Store involved

- **Your iPhone:** with the paid Apple Developer membership, plug the iPhone into the Mac mini, open the project in Xcode and press Run. It installs directly, with no App Store or review, and the install lasts a year before it needs re-running. iOS apps can only be built on a Mac, so this waits for the Mac mini.
- **Friends' iPhones:** either **TestFlight** (upload from Xcode; friends install the TestFlight app and tap an invite link; the first external build gets a light beta check, usually within a day; this is not an App Store listing), or **Ad Hoc** builds for up to 100 registered iPhones per year.
- **Android:** build an APK and send it; people allow "install unknown apps" once. Or use Google Play's internal testing track (a $25 one-off developer fee).

## Paid plan (later): cloud storage

- Store documents and backups in **S3-compatible storage**. Cloudflare **R2** is recommended over Amazon S3 because it has the same API but no download (egress) fees, and it sits next to the tunnel and the cloud service. Amazon S3 works with the same code if preferred.
- **Encrypt on the hub before upload**, with a key only the household has, so we can't read their invoices. This makes the GDPR position much simpler.
- In Django this is a storage backend swap (`django-storages`), with the local folder kept as a cache.
- Natural tiers: **Free** (local only, plus phone access through the tunnel); **Paid** (off-site encrypted backups, then document storage in the cloud, so files open on phones even when the hub is off). A later option is a fully hosted hub for people with no always-on computer.

## Build order

1. ~~**Hub everywhere:** one hub for Windows, Docker and Linux; onboarding; discovery; Devices switch.~~ Done.
2. ~~**Mobile app, home Wi-Fi:** find hub (mDNS, QR, address), remember it, open it, switch homes.~~ Done; first device test on the Mac mini.
3. ~~**Home Inventory Cloud:** accounts, the hub directory, tunnel provisioning, sticker redirects (Cloudflare Worker + D1).~~ Built in `cloud/`. Deploying it needs the product name and domain.
4. **Hub side:** ~~the Away from home page, bundled `cloudflared` (Windows, Mac, Docker), the tunnel's private server with remote-request rules.~~ Built. Still to do: bundled `cloudflared` (Windows) / tunnel in the container (Docker), trusted cloud sign-in tokens, family invites. The Windows app keeps running in the system tray when its window is closed, and starts with Windows.
5. **Mobile app, anywhere:** ~~sign in with the cloud account, remember the HTTPS address and fall back to it off the Wi-Fi.~~ Built (hidden until `CLOUD` is set). Still to do: native scanner button, then TestFlight and an Android APK for friends.
6. **Paid storage:** encrypted R2 backups, then documents.

## Open questions

1. The product name and domain (needed for hub addresses, sticker links and app store listings).
2. Sign-in style: email + password, or also "Sign in with Apple / Google" (Apple requires Sign in with Apple if other social logins are offered).
