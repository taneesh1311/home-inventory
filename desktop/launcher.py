"""Home Inventory for Windows: the same Django app, running privately on this PC in its own window.

What happens when someone opens the app:
  1. First run only: a setup wizard asks for the house name, logo, colour, font and data folder,
     then remembers the folder in %APPDATA%\\HomeInventory\\config.json.
  2. Django starts on 127.0.0.1 (never reachable from other devices) with waitress as the web server.
  3. The document reader (the NAS "worker") and the nightly backup run as background threads.
  4. A native window (Microsoft Edge WebView2, built into Windows 10/11) opens the app, signed in
     with a one-time launch token, so there is no account or password to manage.
Closing the window stops everything.

Run from source:  .venv-desktop\\Scripts\\python desktop\\launcher.py  [--browser] [--reset]
"""
import base64
import ctypes
import datetime as dt
import io
import json
import logging
import os
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_ID = "HomeInventory"
PRODUCT = "Home Inventory"
PREFERRED_PORT = 8381
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
SETUP_DIR = ROOT / "desktop" / "setup"
STYLE = ROOT / "catalog" / "static" / "catalog" / "style.css"
KEEP_BACKUPS = 14
log = logging.getLogger("inventory.desktop")


# ---------- small helpers ----------

def app_folder():
    folder = Path(os.environ.get("APPDATA") or Path.home()) / APP_ID
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def documents_folder():
    """The user's real Documents folder, even when OneDrive has moved it."""
    if os.name == "nt":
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


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def free_port():
    for port in (PREFERRED_PORT, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return probe.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free local port.")


def open_in_browser(url):
    print(url, flush=True)
    if not os.environ.get("INVENTORY_NO_BROWSER"):  # tests drive their own browser
        webbrowser.open(url)


def message_box(text, title=PRODUCT):
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    else:
        print(text, file=sys.stderr)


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


def setup_logging():
    log_file = app_folder() / "app.log"
    if log_file.exists() and log_file.stat().st_size > 2_000_000:
        log_file.replace(log_file.with_suffix(".old.log"))
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    if sys.stdout is None or sys.stderr is None:  # windowed build has no console
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def add_ocr_tools_to_path():
    """Use Tesseract (image OCR) and Poppler (PDF previews) when they are bundled or installed."""
    candidates = [ROOT / "tools" / "tesseract", ROOT / "tools" / "poppler" / "bin",
                  Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR"]
    extra = [str(p) for p in candidates if p.is_dir()]
    if extra:
        os.environ["PATH"] = os.pathsep.join([*extra, os.environ.get("PATH", "")])


# ---------- first-run setup wizard ----------

class Setup:
    """A tiny local web server for the wizard page; the window shows it before Django exists."""

    def __init__(self, choose_folder):
        self.choose_folder = choose_folder
        self.done = threading.Event()
        self.result = None
        self.app_url = None
        self.error = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"
        threading.Thread(target=self.server.serve_forever, name="setup", daemon=True).start()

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

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    return self._send((SETUP_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
                if self.path == "/style.css":
                    return self._send(STYLE.read_bytes(), "text/css")
                if self.path == "/api/defaults":
                    from catalog import branding
                    return self._send({"documents": str(documents_folder()),
                                       "presets": branding.PRESETS,
                                       "fonts": [[k, label, stack] for k, (label, stack) in branding.FONTS.items()]})
                if self.path == "/api/status":
                    return self._send({"url": setup.app_url, "error": setup.error})
                self._send({"error": "Not found"}, status=404)

            def do_POST(self):
                # Only the wizard page itself may post (stops other web pages poking at this port).
                if self.headers.get("Origin") != setup.url.rstrip("/"):
                    return self._send({"error": "Refused"}, status=403)
                length = int(self.headers.get("Content-Length") or 0)
                if length > 12 * 1024 * 1024:
                    return self._send({"error": "That logo is too large. Use one under 8 MB."}, status=413)
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._send({"error": "Bad request"}, status=400)
                if self.path == "/api/browse":
                    return self._send({"path": setup.choose_folder(body.get("current") or str(documents_folder()))})
                if self.path == "/api/finish":
                    try:
                        setup.finish(body)
                    except ValueError as problem:
                        return self._send({"error": str(problem)}, status=400)
                    return self._send({"ok": True})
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
            raise ValueError("Choose a full folder path, like C:\\Users\\you\\Documents\\Home Inventory.")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".write-test"
            probe.write_text("ok")
            probe.unlink()
        except OSError:
            raise ValueError("That folder can't be used. Choose one you can save files in.")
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
        write_json(app_folder() / "config.json", {"data_dir": str(folder.resolve())})
        self.result = folder.resolve()
        self.done.set()


def create_layout(folder):
    for name in ("Documents", "Thumbnails", "Branding", "Backups"):
        (folder / name).mkdir(exist_ok=True)
    readme = folder / "READ ME.txt"
    if not readme.exists():
        readme.write_text(
            "This folder belongs to your Home Inventory app.\n\n"
            "  Documents\\   invoices, manuals and photos you added (stored by fingerprint, named in the app)\n"
            "  Thumbnails\\  small previews of each document\n"
            "  Branding\\    your logo and the icons made from it\n"
            "  Backups\\     one backup ZIP per day, the newest 14 kept\n"
            "  inventory.sqlite3  the database (items, groups, purchases)\n\n"
            "Add, rename and delete things in the app, not here. To be safe, copy the Backups folder\n"
            "to another drive or cloud storage now and then.\n", encoding="utf-8")


# ---------- the app itself ----------

def start_django(data_dir, token):
    os.environ.update({
        "DJANGO_SETTINGS_MODULE": "config.settings",
        "INVENTORY_DATA": str(data_dir),
        "INVENTORY_DESKTOP": "1",
        "INVENTORY_DESKTOP_TOKEN": token,
        "INVENTORY_BACKUPS": str(Path(data_dir) / "Backups"),
        "INVENTORY_HOSTS": "127.0.0.1,localhost",
    })
    create_layout(Path(data_dir))
    import django
    from django.core.management import call_command
    django.setup()
    call_command("migrate", interactive=False, verbosity=0)
    from django.core.wsgi import get_wsgi_application
    from waitress import create_server
    server = create_server(get_wsgi_application(), host="127.0.0.1", port=free_port(), threads=8,
                           ident=PRODUCT, max_request_body_size=80 * 1024 * 1024)
    threading.Thread(target=server.run, name="web", daemon=True).start()
    threading.Thread(target=document_reader, name="reader", daemon=True).start()
    threading.Thread(target=nightly_backups, args=(Path(data_dir) / "Backups",), name="backup", daemon=True).start()
    return server, f"http://127.0.0.1:{server.effective_port}"


def document_reader():
    """The NAS worker container, as a thread: read queued invoices one at a time."""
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


def nightly_backups(folder):
    """The NAS backup container, as a thread: one backup a day (also on first start), keep the newest 14."""
    from django.core.management import call_command
    from django.db import close_old_connections
    marker = folder / ".last-backup"
    while True:
        today = dt.date.today().isoformat()
        if (marker.read_text().strip() if marker.exists() else "") != today:
            try:
                close_old_connections()
                call_command("inventory_backup", directory=Path(folder), stdout=io.StringIO())
                marker.write_text(today)
                for old in sorted(folder.glob("inventory-*.zip"))[:-KEEP_BACKUPS]:
                    old.unlink()
                log.info("Backup written")
            except Exception:
                log.exception("Backup failed; retrying in 15 minutes")
                time.sleep(15 * 60)
                continue
        time.sleep(10 * 60)


def running_instance():
    """If the app is already open, return its sign-in address so a second launch reuses it."""
    state = read_json(app_folder() / "running.json")
    if not state.get("url"):
        return None
    try:
        urllib.request.urlopen(state["url"] + "/login/", timeout=2).close()
        return f'{state["url"]}/_desktop/enter/?t={state["token"]}'
    except Exception:
        return None


def window_title(data_dir):
    from catalog import branding
    return branding.load(data_dir)["app_name"] if data_dir else PRODUCT


SPLASH = """<!doctype html><meta charset="utf-8"><body style="margin:0;display:grid;place-items:center;height:100vh;
font:600 16px 'Segoe UI',sans-serif;background:#F4F2EA;color:#2E3527">Opening your inventory…</body>"""


def main():
    if run_python_snippet():
        return
    setup_logging()
    add_ocr_tools_to_path()
    os.environ.setdefault("INVENTORY_BRANDING_FOLDER", "Branding")
    sys.path.insert(0, str(ROOT))
    use_browser = "--browser" in sys.argv
    config_file = app_folder() / "config.json"
    if "--reset" in sys.argv and config_file.exists():
        config_file.unlink()

    existing = running_instance()
    data_dir = read_json(config_file).get("data_dir")
    if data_dir and not Path(data_dir).is_dir():
        message_box(f"Your inventory folder is missing:\n{data_dir}\n\nReconnect the drive, or choose a folder again.")
        data_dir = None

    token = secrets.token_urlsafe(32)
    state = {}

    def boot(window=None, setup=None):
        nonlocal data_dir
        try:
            if existing:
                return window.load_url(existing) if window else open_in_browser(existing)
            if setup:
                setup.done.wait()
                data_dir = str(setup.result)
            server, url = start_django(data_dir, token)
            state["server"] = server
            write_json(app_folder() / "running.json", {"url": url, "token": token, "pid": os.getpid()})
            enter = f"{url}/_desktop/enter/?t={token}"
            if setup:
                setup.app_url = enter  # the wizard page moves itself on
            elif window:
                window.load_url(enter)
            else:
                open_in_browser(enter)
            if window:
                window.set_title(window_title(data_dir))
        except Exception as problem:
            log.exception("Start-up failed")
            if setup:
                setup.error = str(problem)
            message_box(f"{PRODUCT} could not start.\n\n{problem}\n\nDetails are in {app_folder() / 'app.log'}")
            os._exit(1)

    if use_browser:
        setup = None if (data_dir or existing) else Setup(choose_folder=tk_choose_folder)
        if setup:
            open_in_browser(setup.url)
        boot(setup=setup)
        print("Running. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return

    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    holder = {}

    def choose_folder(current):
        result = holder["window"].create_file_dialog(webview.FileDialog.FOLDER, directory=current)
        return result[0] if result else None

    setup = None if (data_dir or existing) else Setup(choose_folder=choose_folder)
    window = webview.create_window(
        f"Set up {PRODUCT}" if setup else window_title(data_dir),
        url=setup.url if setup else None, html=None if setup else SPLASH,
        width=1280, height=860, min_size=(420, 600), text_select=True)
    holder["window"] = window
    webview.start(boot, (window, setup), private_mode=False, storage_path=str(app_folder() / "webview"))
    # Window closed: stop the web server and leave.
    if state.get("server"):
        state["server"].close()
        (app_folder() / "running.json").unlink(missing_ok=True)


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


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.getLogger("inventory.desktop").error(traceback.format_exc())
        message_box(f"{PRODUCT} stopped unexpectedly.\n\n{traceback.format_exc(limit=3)}")
        raise
