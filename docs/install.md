# Installing Home Inventory

Home Inventory works like Home Assistant. One computer in the house is the **hub**: it keeps the database and every document. Everyone else (phones, tablets, other computers) connects to it. The hub has to stay switched on for other devices to reach it.

Pick whichever fits the household:

| Option | Best for | Phones can connect |
|---|---|---|
| **Windows or Mac app** | A family PC, Mac or laptop that's usually on. Easiest: a normal installer. | Yes, once you turn on **Devices** |
| **NAS** (QNAP, Synology, Unraid, TrueNAS) | Always on, low power. Recommended if you have one. | Yes |
| **Mini PC, Raspberry Pi or any Linux machine** | A small always-on box. | Yes |
| **Virtual machine** (Proxmox, Hyper-V, VirtualBox, ESXi) | People who already run a home server. | Yes |

Every option runs the same hub code (`inventory_hub`), so the app looks and behaves the same everywhere.

---

## Windows or Mac app

**Mac:** download `HomeInventory-<version>-arm64.dmg` (Apple Silicon) or `-x86_64.dmg` (Intel) from the latest release, open it and drag **Home Inventory** to Applications. The rest is the same as Windows below. See [desktop-app.md](desktop-app.md#the-mac-app) for the one-time Open Anyway step while builds are unsigned.

**Windows:**

1. Download `HomeInventory-Setup-<version>.exe` from the [latest release](https://github.com/taneesh1311/home-inventory/releases/latest) and run it. It installs for your Windows account only and doesn't need administrator rights.
2. The first start asks for your house name, logo, colours, font and where to keep your files (default: `Documents\<House> Inventory`).
3. To use phones, open **Devices** in the app and press **Let phones connect**. You'll choose a password for your account, and Windows asks once whether to allow the app on your network: choose **Private networks**.

More detail: [desktop-app.md](desktop-app.md).

---

## Docker (NAS, mini PC, Raspberry Pi, Linux, VM)

The hub is one container: `ghcr.io/taneesh1311/home-inventory`. It runs on Intel/AMD (`amd64`) and ARM (`arm64`, for example a Raspberry Pi 4/5 or an ARM NAS).

The simplest way is the ready-made [`compose.yaml`](../compose.yaml):

```sh
mkdir home-inventory && cd home-inventory
curl -fsSLO https://raw.githubusercontent.com/taneesh1311/home-inventory/main/compose.yaml
docker compose up -d
```

Or as a single command:

```sh
docker run -d --name home-inventory --restart unless-stopped --network host \
  -e INVENTORY_MDNS=1 -e TZ=Europe/London -v inventory-data:/data \
  ghcr.io/taneesh1311/home-inventory:latest
```

Then open **http://\<the machine's address\>:8381** in a browser. The first visit asks for the house name and creates the owner account. That's the whole setup.

### Settings

All optional, set as environment variables:

| Variable | Default | What it does |
|---|---|---|
| `INVENTORY_PORT` | `8381` | The port the hub listens on. |
| `INVENTORY_MDNS` | off | `1` announces the hub on the home network so the phone app finds it by itself. Needs host networking. |
| `INVENTORY_BACKUPS` | `/data/backups` | Where nightly backups go (the newest 14 are kept). Point it at a second disk or share if you can. |
| `INVENTORY_HOSTS` | `local` | Names the hub answers to. `local` means any IP address, `localhost`, `<name>.local` or a one-word name like `nas`; other web addresses are refused, so a website can't trick your browser into talking to the hub. To use your own domain, add it: `local,inventory.example.com`. |
| `TZ` | UTC | Your time zone, for dates and the nightly backup. |

### Keeping the data in a NAS folder

The compose file stores data in a Docker volume, which needs no setup. To keep it in a shared folder you can browse instead, replace `inventory-data:/data` with `/path/to/folder:/data` and let the container's user (ID 10001) write to it:

```sh
sudo mkdir -p /path/to/folder && sudo chown 10001:10001 /path/to/folder
```

### QNAP (Container Station)

1. Install **Container Station** from the App Center.
2. **Applications → Create**, name it `home-inventory`, paste the contents of `compose.yaml`, and press **Create**.
3. Open `http://<nas-address>:8381`.

### Synology (Container Manager, DSM 7.2+)

1. Install **Container Manager** from Package Center.
2. **Project → Create**, name it `home-inventory`, choose a folder (e.g. `/docker/home-inventory`), pick **Create docker-compose.yml** and paste `compose.yaml`.
3. Finish the wizard, then open `http://<nas-address>:8381`.

### Unraid

**Docker → Add Container**, then set:
- Repository: `ghcr.io/taneesh1311/home-inventory:latest`
- Network type: `host`
- Variable `INVENTORY_MDNS` = `1`
- Path: container `/data` → host `/mnt/user/appdata/home-inventory`

Run `chown -R 10001:10001 /mnt/user/appdata/home-inventory` once from the terminal, then open `http://<unraid-address>:8381`.

### Raspberry Pi, mini PC or Linux

Install Docker (`curl -fsSL https://get.docker.com | sh`), then use the compose steps above. A Raspberry Pi 4 or 5 booting from an SSD (not just an SD card) is plenty.

### Virtual machine (Proxmox, Hyper-V, VirtualBox, ESXi)

Create a small Debian or Ubuntu Server VM (2 CPUs, 2 GB RAM, 20 GB disk plus room for documents), give it a **bridged** network adapter so it's on your home network, install Docker, and follow the compose steps.

### Advanced: your own domain with HTTPS

[`deploy/compose.https.yaml`](../deploy/compose.https.yaml) is a multi-container setup with a Caddy HTTPS proxy (DNS-validated certificates) and an optional Tailscale gateway, for people who want the hub on their own domain.

---

## Finding the hub

- **The phone app** finds hubs on the same Wi-Fi by itself, or you scan the QR code on the hub's **Devices** page.
- **A browser** can use the machine's address, e.g. `http://192.168.1.50:8381`. When network announcements are on, `http://<house>-inventory.local:8381` also works on most computers and iPhones.
- **Away from home** (phone access over mobile data, with no VPN or router changes) is on the globe button for admins. It needs Home Inventory Cloud (`INVENTORY_CLOUD_URL`), see [../cloud/README.md](../cloud/README.md). The container already includes `cloudflared`.

## Updating

- Windows app: install the newer Setup over the top. Your data folder is left alone.
- Docker: `docker compose pull && docker compose up -d`. On a NAS, use Container Station / Container Manager's update or recreate action.

Database changes are applied automatically when the new version starts. Copy the newest backup somewhere safe before a big update.

## Backups and restoring

The hub writes one backup a day (a ZIP holding the database and every document it references) and keeps the newest 14: `Backups\` in the Windows app's folder, `/data/backups` in Docker. Copy them somewhere else now and then.

To restore, unpack a backup into an **empty** folder with the hub stopped, then point the hub at that folder:

```sh
python manage.py inventory_restore inventory-<date>.zip --directory /path/to/empty-folder
```

The command checks every file against the backup's manifest before finishing. Moving between the Windows app and Docker works the same way; re-upload the logo on the Branding page afterwards, since the two keep it in differently named folders.
