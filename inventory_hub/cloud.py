"""Away from home: reach the hub at https://<name>.<cloud domain> through Home Inventory Cloud.

How it works (like Home Assistant's Nabu Casa, without opening any router ports):
  * The household signs in to a Home Inventory Cloud account from the hub and picks an address name.
  * The cloud service creates a Cloudflare Tunnel for this hub and hands back its connection token.
  * The hub runs `cloudflared`, which connects *outwards* and carries https://<name>.<domain> to a
    private server on 127.0.0.1:8382. Inventory data goes straight from the hub to the phone; the cloud
    service never stores or sees it.

Requests arriving that way are marked as remote: they are never treated as coming from this computer,
so actions reserved for the app's own window (and changing remote access itself) can't be done from outside.

The cloud service's address comes from INVENTORY_CLOUD_URL. Until it is set, the feature says it isn't
available yet.
"""
import ipaddress
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import VERSION
from .server import port_free, read_hub, serve, write_hub

log = logging.getLogger("inventory.cloud")
REMOTE_PORT = 8382          # the tunnel's configuration points here (see cloud/src/index.js)
controller = None
URL_FILE = Path(__file__).resolve().parent / "cloud_url.txt"


class CloudError(Exception):
    """Something the person can act on, already worded for them."""


def service_url():
    """INVENTORY_CLOUD_URL, else the address the build baked in (inventory_hub/cloud_url.txt, not in git)."""
    url = os.environ.get("INVENTORY_CLOUD_URL", "").strip()
    if not url:
        try:
            url = URL_FILE.read_text(encoding="utf-8").strip()
        except OSError:
            url = ""
    url = url.rstrip("/")
    if url.startswith("https://") or url.startswith(("http://127.0.0.1", "http://localhost")):
        return url
    return ""


def state(data_dir):
    return dict(read_hub(data_dir).get("cloud") or {})


def _save_state(data_dir, values):
    hub = read_hub(data_dir)
    hub["cloud"] = values
    write_hub(data_dir, hub)


def hostname():
    """The public name remote requests must carry, or "" when remote access is off."""
    return controller.hostname if controller and controller.on else ""


def api(path, body=None, token=None, timeout=30):
    url = service_url()
    if not url:
        raise CloudError("Home Inventory Cloud isn't available yet.")
    request = urllib.request.Request(url + path, method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None)
    request.add_header("User-Agent", f"HomeInventoryHub/{VERSION}")
    request.add_header("Accept", "application/json")
    if body is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (https or local only)
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as problem:
        try:
            message = json.loads(problem.read().decode()).get("error")
        except ValueError:
            message = None
        raise CloudError(message or f"Home Inventory Cloud answered {problem.code}. Try again.") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise CloudError("Couldn't reach Home Inventory Cloud. Check this computer's internet connection.") from None


def connect(data_dir, *, email, password, slug, name, create=False):
    """Sign in (or create the account), link this hub, and turn remote access on."""
    token = api("/api/account", {"email": email, "password": password, "create": bool(create)})["token"]
    # The cloud knows the hub by a private key, not its public id (which /api/hub/info shows), so nobody
    # who has seen the id can claim this hub for their own account first.
    hub = read_hub(data_dir)
    if not hub.get("cloud_key"):
        hub["cloud_key"] = uuid.uuid4().hex
        write_hub(data_dir, hub)
    result = api("/api/hubs", {"hub_id": hub["cloud_key"], "slug": slug, "name": name}, token)
    values = {"service": service_url(), "account": email.strip().lower(), "hostname": result["hostname"],
              "url": result["url"], "sticker_base": result["sticker_base"], "tunnel_token": result["tunnel_token"],
              "on": True}
    _save_state(data_dir, values)
    _default_sticker_link(data_dir, result["sticker_base"])
    if controller:
        controller.apply()
    return values


def set_on(data_dir, on):
    values = state(data_dir)
    if not values.get("tunnel_token"):
        raise CloudError("Link this inventory to a Home Inventory Cloud account first.")
    values["on"] = bool(on)
    _save_state(data_dir, values)
    if controller:
        controller.apply()


def forget(data_dir):
    """Unlink this hub on this side (the address stays reserved for the account)."""
    hub = read_hub(data_dir)
    hub.pop("cloud", None)
    write_hub(data_dir, hub)
    if controller:
        controller.apply()


def _default_sticker_link(data_dir, base):
    """Stickers printed from now on open from anywhere, unless the owner already chose a link."""
    from catalog import branding
    current = branding.load(data_dir)
    if not current.get("sticker_base"):
        branding.save(data_dir, {**current, "sticker_base": base})


# ---------- requests arriving through the tunnel ----------

def remote_app(app):
    """Wrap the Django app for the tunnel's private server: the request really came from the internet."""
    def wrapped(environ, start_response):
        environ["wsgi.url_scheme"] = "https"
        environ["HTTP_X_FORWARDED_PROTO"] = "https"
        environ["inventory.remote"] = True
        # cloudflared connects from 127.0.0.1; the visitor's address is in CF-Connecting-IP. Never let a
        # remote request look like this computer, even if that header is missing or forged.
        visitor = environ.pop("HTTP_CF_CONNECTING_IP", "").strip()
        try:
            address = ipaddress.ip_address(visitor)
            environ["REMOTE_ADDR"] = "0.0.0.0" if address.is_loopback or address.is_unspecified else str(address)
        except ValueError:
            environ["REMOTE_ADDR"] = "0.0.0.0"
        environ.pop("HTTP_X_FORWARDED_FOR", None)
        return app(environ, start_response)
    return wrapped


def cloudflared_path():
    names = ["cloudflared.exe", "cloudflared"] if os.name == "nt" else ["cloudflared"]
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for folder in (base / "tools" / "cloudflared", base.parent / "Resources" / "tools" / "cloudflared"):
        for name in names:
            if (folder / name).is_file():
                return str(folder / name)
    override = os.environ.get("INVENTORY_CLOUDFLARED", "")
    if override and Path(override).is_file():
        return override
    return shutil.which("cloudflared") or ""


class Tunnel:
    """Keeps `cloudflared tunnel run` going, restarting it with a growing pause if it stops."""

    def __init__(self):
        self.process = None
        self.process_lock = threading.Lock()
        self.thread = None
        self.stopping = threading.Event()
        self.connected = False
        self.problem = ""

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive())

    def start(self, token):
        if self.running:
            return
        self.stopping.clear()
        self.thread = threading.Thread(target=self._loop, args=(token,), name="tunnel", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
        with self.process_lock:
            process = self.process
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
        if self.thread:
            self.thread.join(timeout=12)
        self.thread = self.process = None
        self.connected = False

    def _loop(self, token):
        pause = 5
        while not self.stopping.is_set():
            program = cloudflared_path()
            if not program:
                self.problem = "The connection helper (cloudflared) is missing from this installation."
                self.stopping.wait(60)
                continue
            started = time.monotonic()
            try:
                with self.process_lock:
                    if self.stopping.is_set():
                        break
                    self.process = subprocess.Popen(
                        [program, "tunnel", "--no-autoupdate", "run"],
                        env={**os.environ, "TUNNEL_TOKEN": token},        # never on the command line
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace",
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.problem = ""
                for line in self.process.stdout:
                    if "Registered tunnel connection" in line:
                        self.connected = True
                    elif " ERR " in line:
                        log.warning("cloudflared: %s", line.strip()[:300])
                self.process.wait()
            except OSError as error:
                self.problem = f"Couldn't start the connection helper: {error}"
            self.connected = False
            if self.stopping.is_set():
                break
            pause = 5 if time.monotonic() - started > 120 else min(pause * 2, 300)
            log.warning("Remote connection stopped; retrying in %s seconds", pause)
            self.stopping.wait(pause)


class RemoteController:
    """The tunnel plus its private server, following the "cloud" settings in hub.json."""

    def __init__(self, app, data_dir):
        self.app = remote_app(app)
        self.data_dir = data_dir
        self.server = None
        self.tunnel = Tunnel()
        self.hostname = ""
        self.on = False
        self.lock = threading.Lock()

    def apply(self):
        with self.lock:
            values = state(self.data_dir)
            want = bool(values.get("on") and values.get("tunnel_token") and values.get("hostname"))
            self.tunnel.stop()
            if not want:
                if self.server:
                    self.server.close()
                    self.server = None
                self.on, self.hostname = False, ""
                return
            if not self.server:
                if not port_free("127.0.0.1", REMOTE_PORT):
                    self.on = False
                    raise CloudError(f"Port {REMOTE_PORT} on this computer is in use by another program.")
                self.server = serve(self.app, "127.0.0.1", REMOTE_PORT, "remote")
            self.hostname = values["hostname"].lower()
            _allow_host(self.hostname)
            self.on = True
            self.tunnel.start(values["tunnel_token"])

    def status(self):
        if not self.on:
            return "off"
        if self.tunnel.problem:
            return "problem"
        return "connected" if self.tunnel.connected else "connecting"

    def stop(self):
        with self.lock:
            self.tunnel.stop()
            if self.server:
                self.server.close()
                self.server = None
            self.on = False


def _allow_host(name):
    """Hubs with a fixed host list (INVENTORY_HOSTS without "local") also accept the remote name."""
    from django.conf import settings
    if not getattr(settings, "INVENTORY_LOCAL_HOSTS", False) and name not in settings.ALLOWED_HOSTS:
        settings.ALLOWED_HOSTS.append(name)


def install(app, data_dir):
    """Called once at start-up by the desktop app and the headless hub."""
    global controller
    controller = RemoteController(app, data_dir)
    try:
        controller.apply()
    except CloudError as problem:
        log.warning("Remote access not started: %s", problem)
    return controller


def status():
    return controller.status() if controller else "off"


def problem():
    return controller.tunnel.problem if controller else ""
