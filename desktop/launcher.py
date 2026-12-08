"""YourInventory for Windows and Mac: the same Django app, running privately on this computer in its own window.

What happens when someone opens the app:
  1. First run only: a setup wizard asks for the house name, logo, colour, font and data folder,
     then remembers the folder in config.json in the app folder (%APPDATA%\\HomeInventory on Windows,
     ~/Library/Application Support/HomeInventory on a Mac).
  2. The hub (inventory_hub) starts on 127.0.0.1 (not reachable from other devices) with waitress.
  3. The document reader (the NAS "worker") and the nightly backup run as background threads.
  4. A native window (Edge WebView2 on Windows, WebKit on a Mac) opens the app, signed in
     with a one-time launch token, so there is no account or password to manage.
Closing the window hides it on Windows and Mac. Quit from the tray or menu bar to stop the hub.

Run from source, inside .venv-desktop:  python desktop/launcher.py  [--browser] [--background] [--reset]
"""
import base64
import ctypes
import io
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import queue
import secrets
import subprocess
import tempfile
import sys
import threading
import time
import traceback
import uuid
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(ROOT))

from desktop import background, tray
from inventory_hub import updates

APP_ID = "HomeInventory"
PRODUCT = "YourInventory"
SETUP_DIR = ROOT / "desktop" / "setup"
STYLE = ROOT / "catalog" / "static" / "catalog" / "style.css"
log = logging.getLogger("inventory.desktop")
IS_MAC = sys.platform == "darwin"
IS_WINDOWS = os.name == "nt"


# ---------- small helpers ----------

def app_folder():
    """Settings, logs and the window's storage (not the household's data)."""
    if IS_WINDOWS:
        base = Path(os.environ.get("APPDATA") or Path.home())
    elif IS_MAC:
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    folder = base / APP_ID
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def documents_folder():
    """The user's real Documents folder, even when OneDrive has moved it."""
    if IS_WINDOWS:
        try:
            folder_id = uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}")  # FOLDERID_Documents
            guid = (ctypes.c_byte * 16).from_buffer_copy(folder_id.bytes_le)
            path = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(path)) == 0:
                value = path.value
                ctypes.windll.ole32.CoTaskMemFree(path)
                return Path(value)
        except Exception:
            log.exception("Could not read the Documents folder location")
    return Path.home() / "Documents"


def open_in_browser(url):
    if os.environ.get("INVENTORY_NO_BROWSER"):
        if sys.__stdout__ is not None:  # explicit test mode, never write sign-in URLs to app.log
            print(url, file=sys.__stdout__, flush=True)
    else:
        webbrowser.open(url)


def message_box(text, title=PRODUCT):
    if IS_WINDOWS:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
        return
    print(text, file=sys.stderr)
    if IS_MAC:
        # The text and title go in as arguments, never into the script itself.
        script = ('on run argv\n display dialog (item 1 of argv) with title (item 2 of argv) '
                  'buttons {"OK"} default button 1 with icon caution\nend run')
        try:
            subprocess.run(["osascript", "-e", script, text, title], timeout=600, check=False)
        except (OSError, subprocess.SubprocessError):
            pass



def run_python_snippet():
    """intake.py reads PDFs with `sys.executable -X utf8 -c <script> <pdf>`. In the packaged app
    sys.executable is this program, so act as that tiny Python for the one script and exit."""
    args = sys.argv[1:]
    if args[:2] == ["-X", "utf8"]:
        args = args[2:]
    if len(args) < 2 or args[0] != "-c":
        return False
    if sys.stdout is None:  # windowed build: write to the handle the parent passed us
        sys.stdout = io.TextIOWrapper(os.fdopen(1, "wb"), encoding="utf-8")
    sys.argv = ["-c", *args[2:]]
    exec(compile(args[1], "<snippet>", "exec"), {"__name__": "__main__"})
    sys.stdout.flush()
    return True


class WindowLogStream(io.TextIOBase):
    """Capture console output in windowed bundles without a second open handle on the log."""
    encoding = "utf-8"

    def __init__(self, handler, level):
        self.handler = handler
        self.level = level

    def write(self, text):
        for line in text.splitlines():
            if line.strip():
                record = logging.LogRecord("desktop.console", self.level, "", 0, line, (), None)
                self.handler.handle(record)
        return len(text)


def setup_logging():
    handler = RotatingFileHandler(app_folder() / "app.log", maxBytes=2_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    if sys.stdout is None or sys.stderr is None:
        # A logging failure must not recursively write back through the redirected stderr.
        logging.raiseExceptions = False
        sys.stdout = sys.stdout or WindowLogStream(handler, logging.INFO)
        sys.stderr = sys.stderr or WindowLogStream(handler, logging.ERROR)


def add_ocr_tools_to_path():
    """Use Tesseract (image OCR) and Poppler (PDF previews) when they are bundled or installed."""
    candidates = [ROOT / "tools" / "tesseract", ROOT / "tools" / "poppler" / "bin"]
    if IS_WINDOWS:
        candidates.append(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR")
    if IS_MAC:  # apps opened from Finder don't get Homebrew's PATH
        candidates += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    extra = [str(p) for p in candidates if p.is_dir()]
    if extra:
        os.environ["PATH"] = os.pathsep.join([*extra, os.environ.get("PATH", "")])


# ---------- first-run setup wizard ----------

class Setup:
    """A tiny local web server for the wizard page; the window shows it before Django exists."""

    def __init__(self, choose_folder, choose_file=None):
        self.choose_folder = choose_folder
        self.choose_file = choose_file or (lambda current: None)
        self.done = threading.Event()
        self.submission = threading.Lock()
        self.launched = threading.Event()
        self.token = secrets.token_urlsafe(32)
        self.result = None
        self.remote = None  # Join mode: the address of a hub that already runs elsewhere (NAS, always-on PC)
        self.app_url = None
        self.error = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.address = f"127.0.0.1:{self.server.server_address[1]}"
        self.origin = f"http://{self.address}"
        self.url = f"{self.origin}/#{self.token}"
        threading.Thread(target=self.server.serve_forever, name="setup", daemon=True).start()

    def close(self):
        self.done.set()
        self.launched.set()
        self.server.shutdown()
        self.server.server_close()

    def _handler(self):
        setup = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, body, kind="application/json", status=200):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def authorized(self):
                token = self.headers.get("X-Setup-Token", "").encode("utf-8")
                return self.headers.get("Host") == setup.address and secrets.compare_digest(token, setup.token.encode())

            def do_GET(self):
                if self.headers.get("Host") != setup.address:
                    return self._send({"error": "Refused"}, status=403)
                if self.path in ("/", "/index.html"):
                    return self._send((SETUP_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
                if self.path == "/style.css":
                    return self._send(STYLE.read_bytes(), "text/css")
                if self.path == "/api/defaults":
                    if not self.authorized():
                        return self._send({"error": "Refused"}, status=403)
                    from catalog import branding
                    from inventory_hub.folders import default_folder
                    return self._send({"documents": str(documents_folder()), "folder": str(default_folder()),
                                       "sep": os.sep,
                                       "presets": branding.PRESETS,
                                       "fonts": [[k, label, stack] for k, (label, stack) in branding.FONTS.items()]})
                self._send({"error": "Not found"}, status=404)

            def do_POST(self):
                # Only the wizard page itself may post (stops other web pages poking at this port).
                if not self.authorized() or self.headers.get("Origin") != setup.origin:
                    return self._send({"error": "Refused"}, status=403)
                if setup.done.is_set():
                    return self._send({"error": "Setup has already finished."}, status=409)
                try:
                    length = int(self.headers.get("Content-Length", ""))
                    if length < 0:
                        raise ValueError
                except ValueError:
                    return self._send({"error": "Invalid request length"}, status=400)
                if length > 12 * 1024 * 1024:
                    return self._send({"error": "That logo is too large. Use one under 8 MB."}, status=413)
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._send({"error": "Bad request"}, status=400)
                if not isinstance(body, dict):
                    return self._send({"error": "Expected a JSON object"}, status=400)
                if self.path == "/api/browse":
                    return self._send({"path": setup.choose_folder(body.get("current") or str(Path.home()))})
                if self.path == "/api/browse-backup":
                    return self._send({"path": setup.choose_file(body.get("current") or str(Path.home()))})
                if self.path == "/api/check":
                    from inventory_hub.folders import folder_warning
                    folder = str(body.get("folder") or "").strip()
                    return self._send({"warning": folder_warning(folder) if folder else ""})
                if self.path == "/api/find":
                    return self._send({"hubs": find_hubs()})
                if self.path == "/api/join":
                    try:
                        with setup.submission:
                            if setup.done.is_set():
                                return self._send({"error": "Setup has already finished."}, status=409)
                            setup.join(body)
                    except ValueError as problem:
                        return self._send({"error": str(problem)}, status=400)
                    setup.launched.wait()
                    if not setup.app_url:
                        return self._send({"error": setup.error or "YourInventory closed."}, status=503)
                    return self._send({"url": setup.app_url})
                if self.path in ("/api/finish", "/api/restore"):
                    try:
                        with setup.submission:
                            if setup.done.is_set():
                                return self._send({"error": "Setup has already finished."}, status=409)
                            (setup.restore if self.path == "/api/restore" else setup.finish)(body)
                    except ValueError as problem:
                        return self._send({"error": str(problem)}, status=400)
                    setup.launched.wait()
                    if not setup.app_url:
                        return self._send({"error": setup.error or "YourInventory closed."}, status=503)
                    return self._send({"url": setup.app_url})
                self._send({"error": "Not found"}, status=404)

        return Handler

    def finish(self, body):
        from catalog import branding
        values = branding.clean({**body, "logo": False})
        folder = str(body.get("folder") or "").strip()
        if not folder:
            raise ValueError("Choose where to keep your inventory.")
        folder = Path(os.path.expandvars(folder)).expanduser()
        if not folder.is_absolute():
            example = r"C:\Users\you\Documents\YourInventory" if IS_WINDOWS else "/Users/you/Documents/YourInventory"
            raise ValueError(f"Choose a full folder path, like {example}.")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=folder) as probe:
                probe.write(b"ok")
                probe.flush()
        except OSError:
            raise ValueError("That folder can't be used. Choose one you can save files in.")
        from inventory_hub.folders import folder_warning
        warning = folder_warning(folder)
        if warning and not body.get("accept_risk"):
            raise ValueError(warning)
        backup_copy = writable_backup_place(body.get("backup_copy"), folder)
        logo = body.get("logo")
        if logo:
            try:
                raw = base64.b64decode(str(logo).split(",", 1)[-1], validate=True)
            except ValueError:
                raise ValueError("The logo could not be read.")
            branding.save_logo(folder, raw)
            values["logo"] = True
        branding.save(folder, values)
        create_layout(folder)
        if backup_copy:
            from inventory_hub.server import read_hub, write_hub
            write_hub(folder, {**read_hub(folder), "backup_copy": str(backup_copy)})
        self.result = folder.resolve()
        self.done.set()


    def restore(self, body):
        """Restore a backup ZIP (from this or another computer, or a NAS hub) into a new, empty folder."""
        archive = Path(os.path.expandvars(str(body.get("backup") or "").strip())).expanduser()
        if not str(body.get("backup") or "").strip():
            raise ValueError("Choose the backup file to restore.")
        if not archive.is_file() or not zipfile.is_zipfile(archive):
            raise ValueError("That isn't a YourInventory backup. Choose a .zip file from a Backups folder.")
        folder = Path(os.path.expandvars(str(body.get("folder") or "").strip())).expanduser()
        if not str(body.get("folder") or "").strip() or not folder.is_absolute():
            raise ValueError("Choose a full folder path for the restored inventory.")
        if folder.exists() and any(folder.iterdir()):
            raise ValueError("That folder already has files in it. Choose a new, empty folder for the restored inventory.")
        from inventory_hub.folders import folder_warning
        warning = folder_warning(folder)
        if warning and not body.get("accept_risk"):
            raise ValueError(warning)
        restore_backup(archive, folder)
        create_layout(folder)
        self.result = folder.resolve()
        self.done.set()

    def join(self, body):
        """Join mode: this computer doesn't hold the inventory; its window opens a hub that already runs on
        a NAS or another computer."""
        url, info = check_hub(body.get("address"))
        self.remote = {"url": url, "name": info.get("name") or PRODUCT, "id": info.get("id", "")}
        self.done.set()


def restore_backup(archive, folder):
    """Check every file's fingerprint and unpack the backup into folder (which must be new or empty)."""
    from django.core.management.base import CommandError
    from catalog.management.commands.inventory_restore import Command
    try:
        Command(stdout=io.StringIO()).handle(archive=Path(archive), directory=Path(folder))
    except (CommandError, KeyError, OSError, ValueError, zipfile.BadZipFile) as problem:
        log.warning("Restore of %s failed: %s", archive, problem)
        raise ValueError(f"That backup couldn't be restored ({problem}). Try an older backup.") from None


def hub_address(text):
    """'192.168.1.50', 'nas.local:8381', 'http://x:8381/inventory/' -> 'http://x:8381'."""
    from urllib.parse import urlsplit
    text = str(text or "").strip()
    if not text:
        raise ValueError("Type the hub's address, like 192.168.1.50:8381.")
    if "://" not in text:
        text = "http://" + text
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("That doesn't look like an address. Try something like 192.168.1.50:8381.")
    port = parts.port or (8381 if parts.scheme == "http" else None)
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"{parts.scheme}://{host}" + (f":{port}" if port else "")


def check_hub(address, timeout=5):
    """The hub's address and its /api/hub/info, or ValueError in plain words."""
    import urllib.request
    url = hub_address(address)
    try:
        with urllib.request.urlopen(url + "/api/hub/info", timeout=timeout) as response:
            info = json.load(response)
    except (OSError, ValueError):
        raise ValueError(f"Couldn't reach YourInventory at {url}. Check the hub is switched on and this computer is "
                         "on the same network.")
    if not isinstance(info, dict) or info.get("app") != "home-inventory":
        raise ValueError(f"{url} is not a YourInventory hub.")
    if not info.get("onboarded", True):
        raise ValueError(f"The hub at {url} isn't set up yet. Open {url} in a browser to name the home first.")
    return url, info


def find_hubs(wait=3.0):
    """Hubs announcing themselves on this network (Bonjour), for the Join screen."""
    from inventory_hub import SERVICE_TYPE
    try:
        from zeroconf import ServiceBrowser, Zeroconf
    except ImportError:
        return []
    found = {}

    class Listener:
        def add_service(self, zc, kind, name):
            info = zc.get_service_info(kind, name, timeout=1500)
            if not info or not info.parsed_addresses():
                return
            props = {k.decode(): (v or b"").decode(errors="replace") for k, v in info.properties.items()}
            address = next((a for a in info.parsed_addresses() if ":" not in a), info.parsed_addresses()[0])
            host = f"[{address}]" if ":" in address else address
            found[props.get("id") or name] = {"name": props.get("name") or name.split(".")[0],
                                              "house": props.get("house", ""), "url": f"http://{host}:{info.port}"}

        def update_service(self, *args):
            pass

        def remove_service(self, *args):
            pass

    try:
        zc = Zeroconf()
    except OSError:
        log.exception("Could not search the network for hubs")
        return []
    try:
        ServiceBrowser(zc, SERVICE_TYPE, Listener())
        time.sleep(wait)
    finally:
        zc.close()
    return sorted(found.values(), key=lambda hub: hub["name"].lower())


def writable_backup_place(value, inventory):
    """The optional second place for backup copies (USB drive, NAS folder, OneDrive...), checked now."""
    value = str(value or "").strip()
    if not value:
        return None
    place = Path(os.path.expandvars(value)).expanduser()
    if not place.is_absolute():
        raise ValueError("Choose a full folder path for the backup copies, or leave it empty.")
    if place.resolve() == Path(inventory).resolve() or Path(inventory).resolve() in place.resolve().parents:
        raise ValueError("Choose a backup place outside the inventory folder, ideally on another drive.")
    try:
        place.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=place) as probe:
            probe.write(b"ok")
    except OSError:
        raise ValueError("The backup place can't be used. Is the drive connected? Choose another, or leave it empty.")
    return place


def create_layout(folder):
    for name in ("Documents", "Thumbnails", "Branding", "Backups"):
        (folder / name).mkdir(exist_ok=True)
    readme = folder / "READ ME.txt"
    if not readme.exists():
        readme.write_text(
            "This folder belongs to your YourInventory app.\n\n"
            f"  Documents{os.sep}   invoices, manuals and photos you added (stored by fingerprint, named in the app)\n"
            f"  Thumbnails{os.sep}  small previews of each document\n"
            f"  Branding{os.sep}    your logo and the icons made from it\n"
            f"  Backups{os.sep}     one backup ZIP per day, the newest 14 kept\n"
            "  inventory.sqlite3  the database (items, groups, purchases)\n\n"
            "Add, rename and delete things in the app, not here. Keep this folder on this computer's own disk\n"
            "(not OneDrive, iCloud, Dropbox, a USB stick or a network drive). Backups can also be copied\n"
            "to a second place you choose, such as a USB drive or a NAS folder.\n", encoding="utf-8")


# ---------- the app itself ----------

def start_django(data_dir, token):
    """Start the shared hub (inventory_hub) the desktop way: a private server for this window on a
    random loopback port, plus the home-network server on 8381 when phones are allowed to connect."""
    from inventory_hub import server as hub
    data_dir = Path(data_dir)
    create_layout(data_dir)
    hosts = "local"  # this PC by any home-network address, even after the router changes it
    hub.configure(data_dir, desktop=True, token=token, hosts=hosts, backups=data_dir / "Backups")
    app = hub.boot()
    hub.start_background(data_dir / "Backups")
    from inventory_hub import runtime
    runtime.controller = runtime.LanController(app, data_dir)
    if hub.read_hub(data_dir).get("lan"):
        try:
            runtime.controller.start()
        except OSError:
            log.exception("Could not reopen the home-network connection")
    from inventory_hub import cloud
    cloud.install(app, data_dir)  # Away from home, if it was turned on
    return app


def desktop_user_agent():
    """A normal browser user agent plus YourInventoryDesktop, so a hub this computer joins keeps it signed in."""
    from inventory_hub import VERSION
    system = "Windows NT 10.0; Win64; x64" if IS_WINDOWS else "Macintosh; Intel Mac OS X 10_15_7" if IS_MAC else "X11; Linux x86_64"
    engine = "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15" if IS_MAC else \
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
    return f"Mozilla/5.0 ({system}) {engine} YourInventoryDesktop/{VERSION}"


def window_title(data_dir):
    from catalog import branding
    return branding.load(data_dir)["app_name"] if data_dir else PRODUCT


SPLASH = """<!doctype html><meta charset="utf-8"><body style="margin:0;display:grid;place-items:center;height:100vh;
font:600 16px 'Segoe UI',-apple-system,system-ui,sans-serif;background:#F4F2EA;color:#2E3527">Opening your inventory…</body>"""


def login_registration():
    # A source checkout or test run must not register a developer's Python interpreter.
    if not getattr(sys, "frozen", False):
        return None
    if IS_WINDOWS:
        import winreg
        return background.WindowsLogin(winreg, sys.executable)
    if IS_MAC:
        agent = Path.home() / "Library" / "LaunchAgents" / f"{background.AGENT_LABEL}.plist"
        return background.MacLogin(agent, sys.executable)
    return None


def relay_launch(lock, state_file, command):
    if command == "background":
        return 0
    if IS_WINDOWS and command == "show":
        pid = background.read_json(state_file).get("pid")
        if type(pid) is int and 0 < pid < 2**32:
            ctypes.windll.user32.AllowSetForegroundWindow(ctypes.c_uint(pid))
    if not background.signal_instance(state_file, command):
        if command != "quit" or not lock.acquire():
            log.warning("Could not contact the running YourInventory process")
            return 1
        lock.close()
        return 0
    if command == "quit":
        # Setup must be able to replace the binary as soon as the hub's cleanup finishes.
        deadline = time.monotonic() + 35
        while not lock.acquire():
            if time.monotonic() >= deadline:
                return 1
            time.sleep(0.1)
        lock.close()
    return 0


class DesktopHub:
    def __init__(self, folder, *, hidden, browser):
        self.folder = folder
        self.config_lock = threading.Lock()
        self.config_file = folder / "config.json"
        self.state_file = folder / "running.json"
        self.config = background.read_json(self.config_file)
        folder_value = self.config.get("data_dir")
        self.data_dir = folder_value if isinstance(folder_value, str) else None
        remote = self.config.get("remote_hub")
        self.remote_hub = remote if isinstance(remote, dict) and isinstance(remote.get("url"), str) else None
        self.hidden = hidden
        self.browser = browser
        self.token = secrets.token_urlsafe(32)
        self.commands = queue.Queue()
        self.stopping = threading.Event()
        self.awake = background.KeepAwake()
        self.login = login_registration() if not browser else None
        self.tray = None
        self.window = None
        self.setup = None
        self.boot_thread = None
        self.server = None
        self.ready = False
        self.error = None
        self.closed = False
        self.mac_termination_pending = False

    def save_config(self, **changes):
        with self.config_lock:
            updated = {**self.config, **changes}
            background.write_json(self.config_file, updated)
            self.config = updated

    def open(self):
        from inventory_hub import server as hub

        self.listener = background.DesktopListener(self.token, self.commands.put)
        self.server = hub.serve(self.listener, "127.0.0.1", 0, "web")
        self.url = f"http://127.0.0.1:{self.server.effective_port}"
        self.enter = f"{self.url}/_desktop/enter/?t={self.token}"
        background.write_json(self.state_file, {"url": self.url, "token": self.token, "pid": os.getpid()})

    def boot(self):
        try:
            if self.setup:
                self.setup.done.wait()
                if self.stopping.is_set():
                    return
                if self.setup.remote:
                    self.remote_hub = self.setup.remote
                    self.save_config(remote_hub=self.remote_hub)
                else:
                    self.data_dir = str(self.setup.result)
                    self.save_config(data_dir=self.data_dir, remote_hub=None)
            if self.stopping.is_set():
                return
            if self.remote_hub:
                # Join mode: no hub here; the window opens the household's hub on the NAS or other computer.
                self.enter = self.remote_hub["url"] + "/"
                self.commands.put("ready")
                return
            self.listener.app = start_django(self.data_dir, self.token)
            self.commands.put("ready")
        except Exception as problem:
            log.exception("Start-up failed")
            self.error = problem
            self.commands.put("failed")

    def initialize_preferences(self):
        try:
            if isinstance(self.login, background.WindowsLogin):
                self.login.initialize()
            elif self.login and ("start_at_login" not in self.config or self.login.enabled()):
                self.login.set_enabled(True)
                if "start_at_login" not in self.config:
                    self.save_config(start_at_login=True)
        except OSError:
            log.exception("Could not register YourInventory to start at login")
        try:
            self.awake.set_enabled(self.config.get("keep_awake", False) and not self.browser)
        except OSError:
            log.exception("Could not prevent idle sleep")
        threading.Thread(target=updates.run, args=(self.stopping,), name="update-check", daemon=True).start()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stopping.set()
        self.commands.put("stop")
        if self.setup:
            self.setup.done.set()
        if self.boot_thread:
            self.boot_thread.join()
        from inventory_hub import cloud, runtime
        for component in (self.awake, runtime.controller, cloud.controller):
            if component:
                try:
                    component.stop()
                except Exception:
                    log.exception("Could not stop a hub component")
        try:
            if self.server:
                # Waitress owns the select loop. Close its sockets on that thread.
                self.server.trigger.pull_trigger(self.server.close)
                self.server.task_dispatcher.shutdown()
            if self.setup:
                self.setup.close()
        finally:
            self.state_file.unlink(missing_ok=True)

    def entries(self):
        from inventory_hub.cloud import status

        connected = {"connected": "Connected", "connecting": "Connecting", "problem": "Connection problem", "off": "Off"}
        try:
            starts_at_login = self.login.enabled() if self.login else False
        except OSError:
            starts_at_login = False
        yield f"Open {PRODUCT}", "show", True, None
        yield "Phones and devices", "devices", self.ready, None
        if self.remote_hub:
            yield "Start when the computer starts", "login", self.ready and self.login is not None, starts_at_login
            yield "Set up again…", "setup-again", self.ready, None
            yield f"Quit {PRODUCT}", "quit", True, None
            return
        yield f"Away from home: {connected[status()]}", "remote", self.ready, None
        yield "Start when the computer starts", "login", self.ready and self.login is not None, starts_at_login
        yield "Keep this computer awake", "awake", self.ready, self.config.get("keep_awake", False)
        yield "Open data folder", "folder", self.ready, None
        yield "Set up again or restore a backup…", "setup-again", self.ready, None
        release = updates.available
        if release:
            yield f"Update available: {release.version}", "update", True, None
        yield "Quit YourInventory", "quit", True, None

    def hide_window(self):
        if not self.tray or self.stopping.is_set() or self.quitting:
            return
        self.window.hide()
        if IS_MAC:
            tray.mac_visibility(False)
        self.commands.put("closed-window")
        return False

    def windows_session_close(self, _sender, args):
        # pywebview's closing event has no close reason. Let logoff and Restart Manager proceed.
        if str(args.CloseReason) in ("WindowsShutDown", "TaskManagerClosing"):
            self.quitting = True
            args.Cancel = False

    def show_window(self, route=None):
        if self.browser:
            open_in_browser(self.enter if self.ready else self.setup.url)
            return
        if route and self.ready:
            self.window.load_url((self.remote_hub["url"] if self.remote_hub else self.url) + route)
        if IS_MAC:
            tray.mac_visibility(True)
        if self.window.events.minimized.is_set():
            self.window.events.minimized.clear()
            self.window.restore()
        self.window.show()

    def handle(self, command):
        if command == "ready":
            self.initialize_preferences()
            self.ready = True
            had_setup = self.setup is not None
            if self.setup:
                self.setup.app_url = self.enter
                self.setup.close()  # the accepted finish request can deliver its reply after the listener closes
                self.setup = None
            if self.window:
                self.window.set_title(self.remote_hub["name"] if self.remote_hub else window_title(self.data_dir))
                if not had_setup:
                    self.window.load_url(self.enter)
                log.info("Desktop window is ready")
            elif not had_setup:
                open_in_browser(self.enter)
        elif command == "failed":
            if self.setup:
                self.setup.error = str(self.error)
                self.setup.launched.set()
            if not self.hidden:
                message_box(f"{PRODUCT} could not start.\n\n{self.error}\n\nDetails are in {self.folder / 'app.log'}")
            return False
        elif command == "show":
            if not self.browser or self.ready or self.setup:
                self.show_window()
        elif command in ("devices", "remote"):
            self.show_window(f"/settings/{command}/")
        elif command == "folder" and self.data_dir:
            from inventory_hub.server import open_folder
            open_folder(self.data_dir)
        elif command == "login" and self.login:
            enabled = not self.login.enabled()
            self.login.set_enabled(enabled)
            try:
                self.save_config(start_at_login=enabled)
            except OSError:
                self.login.set_enabled(not enabled)
                raise
        elif command == "awake":
            enabled = not self.config.get("keep_awake", False)
            self.awake.set_enabled(enabled)
            try:
                self.save_config(keep_awake=enabled)
            except OSError:
                self.awake.set_enabled(not enabled)
                raise
        elif command == "closed-window" and not self.config.get("close_notice_shown"):
            place = "menu bar" if IS_MAC else "system tray"
            self.tray.notify(f"YourInventory is still running. Find it in the {place}.")
            self.save_config(close_notice_shown=True)
        elif command == "setup-again":
            # Quit, then start a fresh copy that shows the setup wizard. The current folder is untouched and
            # stays the inventory until the wizard finishes with a new choice.
            relaunch_after_quit("--reset")
            return False
        elif command == "update":
            release = updates.available
            if release:
                webbrowser.open(release.url)
        return True

    def start_boot(self):
        self.boot_thread = threading.Thread(target=self.boot, name="hub-startup", daemon=True)
        self.boot_thread.start()

    def run_commands(self):
        if self.window:
            while not self.window.events.shown.wait(0.1):
                if self.stopping.is_set():
                    return
            if IS_WINDOWS:
                self.window.native.FormClosing += self.windows_session_close
        while not self.stopping.is_set():
            command = self.commands.get()
            if command == "stop":
                return
            if command == "terminate":
                self.mac_termination_pending = True
                command = "quit"
            try:
                if command != "quit" and self.handle(command):
                    continue
            except Exception as error:
                log.exception("Could not %s", command)
                if command == "ready":
                    self.error = error
                    self.quitting = True
                    if self.window:
                        self.window.destroy()
                    return
                if command != "ready" and not self.browser:
                    message_box("YourInventory couldn't make that change. See app.log for details.")
                continue
            self.quitting = True
            if self.window:
                self.window.destroy()
            return

    def run(self):
        self.quitting = False
        if self.browser:
            if not self.data_dir and not self.remote_hub:
                self.setup = Setup(choose_folder=tk_choose_folder, choose_file=tk_choose_file)
                open_in_browser(self.setup.url)
            self.start_boot()
            try:
                self.run_commands()
            except KeyboardInterrupt:
                pass
            return
        import webview

        def choose_folder(current):
            result = self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=current)
            return result[0] if result else None

        def choose_file(current):
            start = current if Path(current).is_dir() else str(Path(current).parent)
            result = self.window.create_file_dialog(webview.FileDialog.OPEN, directory=start,
                                                    file_types=("YourInventory backup (*.zip)",))
            return result[0] if result else None

        if not self.data_dir and not self.remote_hub:
            self.setup = Setup(choose_folder=choose_folder, choose_file=choose_file)
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        self.window = webview.create_window(
            f"Set up {PRODUCT}" if self.setup else self.remote_hub["name"] if self.remote_hub else window_title(self.data_dir),
            url=self.setup.url if self.setup else None, html=None if self.setup else SPLASH,
            width=1280, height=860, min_size=(420, 600), text_select=True, hidden=self.hidden,
        )
        self.tray_image = ROOT / "catalog" / "static" / "catalog" / "brand" / "favicon-48.png"
        if IS_WINDOWS:
            try:
                self.tray = tray.WindowsTray(self.tray_image, self.entries, self.commands.put)
            except Exception:
                log.exception("Could not start the system tray")
                self.window.hidden = False  # keep a visible way to control the hub
        if IS_MAC:
            self.tray = tray.mac_tray(self.tray_image, self.entries, self.commands.put, self.hidden)
        self.window.events.closing += self.hide_window
        self.start_boot()
        worker = threading.Thread(target=self.run_commands, name="desktop-commands", daemon=True)
        worker.start()
        try:
            # The hub pairs a computer that joins it (like a phone), so it stays signed in.
            webview.start(private_mode=False, storage_path=str(self.folder / "webview"), user_agent=desktop_user_agent())
        finally:
            self.stopping.set()
            self.commands.put("stop")
            worker.join(timeout=3)
            try:
                if self.tray:
                    self.tray.stop()
            finally:
                self.close()
                if self.mac_termination_pending:
                    tray.mac_terminate()


def main():
    if run_python_snippet():
        return 0
    folder = app_folder()
    lock = background.InstanceLock(folder / "instance.lock")
    hidden = "--background" in sys.argv
    quit_only = "--quit" in sys.argv
    if "--after-quit" in sys.argv:  # started by "Set up again": wait for the old copy to finish quitting
        deadline = time.monotonic() + 30
        while not lock.acquire():
            if time.monotonic() > deadline:
                return 1
            time.sleep(0.25)
    elif not lock.acquire():
        command = "quit" if quit_only else "background" if hidden else "show"
        result = relay_launch(lock, folder / "running.json", command)
        # The former owner may have exited during boot or teardown, before accepting Show.
        if result == 0 or command != "show" or not lock.acquire():
            return result
    try:
        if quit_only:
            return 0
        setup_logging()
        add_ocr_tools_to_path()
        os.environ.setdefault("INVENTORY_BRANDING_FOLDER", "Branding")
        hub = DesktopHub(folder, hidden=hidden, browser="--browser" in sys.argv)
        if "--reset" in sys.argv and not hidden:
            hub.data_dir = None
            hub.remote_hub = None
        if not hub.data_dir or not Path(hub.data_dir).is_dir():
            if hidden:
                log.info("Background start skipped because the inventory folder is not set up or is unavailable")
                return 0
            if hub.data_dir:
                message_box(f"Your inventory folder is missing:\n{hub.data_dir}\n\nReconnect the drive, or choose a folder again.")
            hub.data_dir = None
        try:
            hub.open()
            hub.run()
        finally:
            hub.close()
        return 1 if hub.error else 0
    finally:
        lock.close()


def relaunch_after_quit(*arguments):
    command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
    flags = {"creationflags": 0x00000008 | 0x00000200} if IS_WINDOWS else {"start_new_session": True}  # detached
    subprocess.Popen([*command, *arguments, "--after-quit"], close_fds=True, **flags)


def tk_choose_folder(current):
    """Folder picker for --browser runs, where there is no app window to own the dialog."""
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return filedialog.askdirectory(initialdir=current, mustexist=False) or None
    finally:
        root.destroy()


def tk_choose_file(current):
    """Backup picker for --browser runs."""
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return filedialog.askopenfilename(initialdir=current, filetypes=[("YourInventory backup", "*.zip")]) or None
    finally:
        root.destroy()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        logging.getLogger("inventory.desktop").error(traceback.format_exc())
        if "--background" not in sys.argv and "--quit" not in sys.argv:
            message_box(f"{PRODUCT} stopped unexpectedly.\n\n{traceback.format_exc(limit=3)}")
        raise
