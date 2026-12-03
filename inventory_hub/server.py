"""Start and run a hub: Django under waitress, the document reader, nightly backups and mDNS discovery."""
import datetime as dt
import io
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from . import DEFAULT_PORT, SERVICE_TYPE, VERSION

log = logging.getLogger("inventory.hub")
KEEP_BACKUPS = 14


# ---------- identity and preferences (hub.json in the data folder) ----------

def hub_file(data_dir):
    return Path(data_dir) / "hub.json"


def read_hub(data_dir):
    """{"id": stable hub id, "lan": devices on the network may connect (Windows app only)}."""
    path = hub_file(data_dir)
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        values = {}
    if not values.get("id"):
        values = {"lan": False, **values, "id": uuid.uuid4().hex}
        write_hub(data_dir, values)
    return values


def write_hub(data_dir, values):
    path = hub_file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(values, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def open_folder(path):
    """Show a folder in File Explorer (Windows) or Finder (Mac)."""
    import subprocess
    import sys
    if os.name == "nt":
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


# ---------- network ----------

def lan_addresses():
    """This machine's IPv4 addresses on the home network (no loopback, no link-local)."""
    found = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # no packet is sent; this just picks the outgoing interface
            found.add(probe.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith(("127.", "169.254.")))


def local_name(house):
    """A friendly network name, e.g. ubery-inventory.local, like homeassistant.local."""
    slug = re.sub(r"[^a-z0-9]+", "-", house.lower()).strip("-")[:40] or "home"
    return f"{slug}-inventory.local"


def port_free(host, port):
    with socket.socket() as probe:
        try:
            probe.bind((host, port))
            return True
        except OSError:
            return False


# ---------- Django ----------

def configure(data_dir, *, desktop=False, token="", hosts="127.0.0.1,localhost", backups=None):
    """Environment for config.settings; call before django.setup()."""
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    os.environ["INVENTORY_DATA"] = str(data_dir)
    os.environ["INVENTORY_HOSTS"] = hosts
    if backups:
        os.environ["INVENTORY_BACKUPS"] = str(backups)
    if desktop:
        os.environ["INVENTORY_DESKTOP"] = "1"
        os.environ["INVENTORY_DESKTOP_TOKEN"] = token


def boot():
    import django
    from django.core.management import call_command
    django.setup()
    call_command("migrate", interactive=False, verbosity=0)
    from django.core.wsgi import get_wsgi_application
    return get_wsgi_application()


def serve(app, host, port, name):
    from waitress import create_server
    server = create_server(app, host=host, port=port, threads=8, ident="Home Inventory",
                           max_request_body_size=80 * 1024 * 1024)
    threading.Thread(target=server.run, name=name, daemon=True).start()
    return server


def start_background(backups):
    threading.Thread(target=document_reader, name="reader", daemon=True).start()
    if backups:
        threading.Thread(target=nightly_backups, args=(Path(backups),), name="backup", daemon=True).start()


def document_reader():
    """Read queued invoices one at a time (the NAS "worker" container, as a thread)."""
    from django.db import close_old_connections
    from catalog.management.commands.inventory_worker import process_one
    while True:
        try:
            close_old_connections()
            if not process_one():
                time.sleep(3)
        except Exception:
            log.exception("Document reader error")
            time.sleep(30)


def copy_latest_backup(folder):
    """Copy the newest backup to the household's second place, if they chose one (hub.json "backup_copy").
    A missing USB drive or NAS is logged and tried again tomorrow; it never stops the hub."""
    from django.conf import settings
    from .folders import copy_backup
    destination = read_hub(settings.DATA).get("backup_copy")
    newest = sorted(Path(folder).glob("inventory-*.zip"))[-1:]
    if not destination or not newest:
        return None
    try:
        copy = copy_backup(newest[0], destination)
        log.info("Backup copied to %s", destination)
        return copy
    except OSError:
        log.exception("Could not copy the backup to %s; it stays in %s", destination, folder)
        return None


def nightly_backups(folder):
    """One backup a day (also on first start); keep the newest 14."""
    from django.core.management import call_command
    from django.db import close_old_connections
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / ".last-backup"
    while True:
        today = dt.date.today().isoformat()
        if (marker.read_text().strip() if marker.exists() else "") != today:
            try:
                close_old_connections()
                call_command("inventory_backup", directory=folder, stdout=io.StringIO())
                marker.write_text(today)
                for old in sorted(folder.glob("inventory-*.zip"))[:-KEEP_BACKUPS]:
                    old.unlink()
                log.info("Backup written")
                copy_latest_backup(folder)
            except Exception:
                log.exception("Backup failed; retrying in 15 minutes")
                time.sleep(15 * 60)
                continue
        time.sleep(10 * 60)


# ---------- discovery ----------

class Announcer:
    """Announce the hub on the home network (mDNS / Bonjour) so the phone app finds it by itself,
    and answer <house>-inventory.local, like homeassistant.local."""

    def __init__(self):
        self.zeroconf = None
        self.info = None
        self.process = None

    def start(self, data_dir, port):
        from zeroconf import ServiceInfo, Zeroconf
        from catalog import branding
        self.stop()
        addresses = lan_addresses()
        if not addresses:
            log.warning("No network address found; not announcing the hub")
            return None
        brand = branding.load(data_dir)
        hub = read_hub(data_dir)
        host = local_name(brand["house"])
        name = f"{brand['app_name']} ({hub['id'][:6]})"
        properties = {"id": hub["id"], "name": brand["app_name"], "house": brand["house"],
                      "version": VERSION, "path": "/"}
        if sys.platform == "darwin" and shutil.which("dns-sd"):
            # macOS: hand the announcement to the system's Bonjour service. A plain Python process is
            # usually not allowed to send on the home network (Local Network privacy), so its multicast
            # fails with "No route to host" and phones never hear the hub.
            self.process = subprocess.Popen(
                ["dns-sd", "-P", name, SERVICE_TYPE.removesuffix(".local."), "local", str(port), host,
                 addresses[0], *(f"{k}={v}" for k, v in properties.items())],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log.info("Announced as http://%s:%s (macOS Bonjour)", host, port)
            return f"http://{host}:{port}"
        self.info = ServiceInfo(
            SERVICE_TYPE, f"{name}.{SERVICE_TYPE}",
            addresses=[socket.inet_aton(a) for a in addresses], port=port, server=host + ".",
            properties=properties)
        self.zeroconf = Zeroconf()
        self.zeroconf.register_service(self.info, allow_name_change=True)
        log.info("Announced as http://%s:%s", host, port)
        return f"http://{host}:{port}"

    def stop(self):
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.process = None
        if self.zeroconf:
            try:
                self.zeroconf.unregister_service(self.info)
                self.zeroconf.close()
            except Exception:
                log.exception("Could not stop the announcement")
        self.zeroconf = self.info = None


# ---------- headless hub (Docker, NAS, VM, Raspberry Pi, Linux) ----------

def run_headless():
    """`python -m inventory_hub`: the always-on server. Settings come from environment variables:
    INVENTORY_DATA (default /data), INVENTORY_PORT (8381), INVENTORY_BACKUPS (default <data>/backups),
    INVENTORY_HOSTS (default "local": any IP address, localhost, *.local or single-word name; add your own
    domain after a comma, e.g. "local,inventory.example.com"),
    INVENTORY_MDNS=1 to announce on the network (needs host networking in Docker),
    INVENTORY_CLOUD_URL for Away from home (Home Inventory Cloud)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    data = Path(os.environ.get("INVENTORY_DATA", "/data")).resolve()
    data.mkdir(parents=True, exist_ok=True)
    port = int(os.environ.get("INVENTORY_PORT", DEFAULT_PORT))
    backups = Path(os.environ.get("INVENTORY_BACKUPS", data / "backups"))
    configure(data, hosts=os.environ.get("INVENTORY_HOSTS", "local"), backups=backups)
    app = boot()
    read_hub(data)
    server = serve(app, "0.0.0.0", port, "web")
    start_background(backups)
    from . import cloud
    cloud.install(app, data)  # Away from home, if it was turned on
    announcer = Announcer()
    if os.environ.get("INVENTORY_MDNS") == "1":
        try:
            announcer.start(data, port)
        except Exception:
            log.exception("Network announcement failed; the hub still works by address")
    addresses = ", ".join(f"http://{a}:{port}" for a in lan_addresses()) or f"port {port}"
    log.info("Home Inventory %s is running: %s", VERSION, addresses)
    # `docker stop`, launchd and kill send SIGTERM: stop the same way as Ctrl+C, so the announcement is
    # withdrawn (on macOS that also ends the dns-sd helper instead of leaving it behind).
    import signal

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        announcer.stop()
        if cloud.controller:
            cloud.controller.stop()
        server.close()
