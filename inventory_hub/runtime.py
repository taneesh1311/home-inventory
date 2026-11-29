"""Live controls the running hub offers to the web app (the Devices page).

The Windows launcher installs a LanController at start-up. Elsewhere (tests, Docker) there is none, and
the hub is already on the network, so these calls only record the preference.
"""
import logging
import threading

from django.conf import settings

from . import DEFAULT_PORT
from .server import Announcer, lan_addresses, local_name, port_free, read_hub, serve, write_hub

log = logging.getLogger("inventory.hub")
controller = None


class LanController:
    """Serves the app on the home network (port 8381) next to the window's private loopback server,
    and announces it so the phone app finds it."""

    def __init__(self, app, data_dir):
        self.app = app
        self.data_dir = data_dir
        self.server = None
        self.port = DEFAULT_PORT
        self.announcer = Announcer()
        self.lock = threading.Lock()

    def start(self):
        with self.lock:
            if self.server:
                return
            if not port_free("0.0.0.0", self.port):
                raise OSError(f"port {self.port} is in use by another program")
            self.server = serve(self.app, "0.0.0.0", self.port, "lan")
            try:
                self.announcer.start(self.data_dir, self.port)
            except Exception:
                log.exception("Network announcement failed; phones can still connect by address")

    def stop(self):
        with self.lock:
            self.announcer.stop()
            if self.server:
                self.server.close()
                self.server = None

    def urls(self):
        from catalog import branding
        name = local_name(branding.load(self.data_dir)["house"])
        return [f"http://{name}:{self.port}", *(f"http://{a}:{self.port}" for a in lan_addresses())]


def set_lan(on):
    values = read_hub(settings.DATA)
    if controller:
        controller.start() if on else controller.stop()
    write_hub(settings.DATA, {**values, "lan": bool(on)})


def lan_urls():
    if controller:
        return controller.urls()
    return [f"http://{a}:{DEFAULT_PORT}" for a in lan_addresses()]
