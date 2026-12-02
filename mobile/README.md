# Home Inventory phone app (iPhone and Android)

One codebase ([Capacitor](https://capacitorjs.com)) for both phones. The app's own screen is small: it finds the household's hub, remembers it, and opens it. Everything after that is the hub's own pages, so the app looks exactly like the computer version, with the household's name, logo and colours.

How it finds the hub:
1. **On this Wi-Fi:** the hub announces itself (`_home-inventory._tcp`, like Home Assistant), and the app lists it. Tap to connect.
2. **QR code:** the hub's **Devices** page shows a code; **Scan the QR code** in the app.
3. **Address:** type what the Devices page shows, e.g. `192.168.1.50:8381`.

The app reopens the last home on launch. Inside a home, the extra house-shaped button in the top bar goes back to the list (**Switch home**). If a hub gets a new address from the router, the app follows it automatically when it sees the hub on the Wi-Fi again.

Away from home: once the hub has it turned on, the app remembers the hub's HTTPS address and uses it whenever the home Wi-Fi isn't reachable. The **Sign in** option (find your homes with a Home Inventory Cloud account) appears once `CLOUD` in `www/app.js` is set to the service's address: see [../cloud/README.md](../cloud/README.md).

## Layout

| Path | What |
|---|---|
| `www/` | The app's screen: `index.html`, `app.js`, `style.css`. Plain HTML/JS, no build step. |
| `capacitor.config.json` | App id and name, user agent (`HomeInventoryApp`, which the hub uses to show **Switch home**), plain-HTTP and navigation rules. |
| `ios/` | The Xcode project. Info.plist has camera, local-network and Bonjour permissions. |
| `android/` | The Android Studio project. The manifest has camera, Wi-Fi multicast and plain-HTTP permissions. |

Plugins: `capacitor-zeroconf` (finding hubs) and `@capacitor-mlkit/barcode-scanning` (QR codes).

After changing anything in `www/` or the config, run `npx cap sync`.

## Your iPhone, straight from the Mac (no App Store)

One-off setup on the Mac mini:
1. Install **Xcode** from the Mac App Store, open it once, and let it install its components.
2. Install Node.js 22 or newer (from nodejs.org, or `brew install node`), and CocoaPods (`brew install cocoapods`).
3. Xcode → Settings → **Accounts** → add your Apple ID (the one with the Developer membership).
4. Clone the repository and run, in `mobile/`:
   ```sh
   npm install
   npm run ios        # syncs and opens the project in Xcode
   ```

   The iOS project uses **CocoaPods**, not Swift Package Manager, because the QR scanner plugin (Google ML Kit) only ships as a pod. Always open `ios/App/App.xcworkspace`, never `App.xcodeproj` (`npm run ios` opens the right one). If `pod install` fails with a Unicode/encoding error, run it with `LANG=en_US.UTF-8`.

Then each time:
1. Plug the iPhone in with a cable and unlock it. Tap **Trust** if asked.
2. On the iPhone, turn on **Settings → Privacy & Security → Developer Mode** (first time only; it restarts the phone).
3. In Xcode, select the **App** target → **Signing & Capabilities** → **Team**: your developer team. Change the **Bundle Identifier** if Xcode says it's taken (see *App id* below).
4. Choose your iPhone at the top of the window and press **Run** (▶).

The first launch asks to **find devices on your local network**: allow it, or the app can't see the hub. Builds made this way keep working for a year.

**Friends' iPhones:** in Xcode, **Product → Archive → Distribute App → TestFlight**, then invite them by email or link from App Store Connect. They install Apple's TestFlight app and tap the invite. No App Store listing is involved.

## Android

Needs [Android Studio](https://developer.android.com/studio) (Windows or Mac).

```sh
npm install
npm run android    # syncs and opens the project in Android Studio
```

- **Your phone:** turn on Developer options and USB debugging, plug it in, and press **Run**.
- **Friends' phones:** **Build → Build App Bundle(s) / APK(s) → Build APK(s)**, then send them the `.apk`. They allow "install unknown apps" once when opening it. Google Play's internal testing track is the tidier option later.

## App id

`com.homeinventory.app` is a placeholder. Choose the real one (reverse domain of the product's domain, e.g. `com.example.inventory`) **before the first TestFlight upload**, because it can't be changed afterwards. Update it in `capacitor.config.json`, in Xcode (Bundle Identifier) and in `android/app/build.gradle` (`applicationId`), then `npx cap sync`.

## Known limits (for now)

- **Plain HTTP on the home network.** A hub on a LAN address can't get a trusted certificate, so the app allows `http://` (iOS `NSAllowsArbitraryLoads`, Android cleartext). Home Inventory Cloud will give every hub an HTTPS address; tighten these settings then, before an App Store release.
- **Links open inside the app.** `allowNavigation` is `*` because a home hub can be at any address. Tighten it to the cloud hub domain once that exists.
- **Scanning stickers inside the hub's pages** uses the browser camera, which phones only allow on HTTPS. Until the hub has HTTPS, that scanner won't open in the app; a native scanner button inside the hub pages is the next step.
