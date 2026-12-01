"""Desktop login registration, power management and local instance control."""
import ctypes
import errno
import hmac
import http.client
import json
import logging
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

log = logging.getLogger("inventory.desktop")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Home Inventory"
STARTUP_KEY = r"Software\HomeInventory"
STARTUP_VALUE = "StartupConfigured"
AGENT_LABEL = "com.homeinventory.desktop"
COMMANDS = {"/_desktop/show/": "show", "/_desktop/quit/": "quit"}
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def write_json(path, value):
    atomic_write(path, json.dumps(value, indent=2).encode("utf-8"))


class WindowsLogin:
    def __init__(self, registry, executable):
        self.registry = registry
        self.command = f'"{executable}" --background'

    def _get(self, key, name):
        reg = self.registry
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, key) as entry:
                return reg.QueryValueEx(entry, name)[0]
        except FileNotFoundError:
            return None

    def enabled(self):
        return bool(self._get(RUN_KEY, RUN_NAME))

    def initialize(self):
        # The installer records its choice even if the user unticked the task.
        current = self._get(RUN_KEY, RUN_NAME)
        if current != self.command and (current or self._get(STARTUP_KEY, STARTUP_VALUE) is None):
            self.set_enabled(True)

    def set_enabled(self, enabled):
        reg = self.registry
        if enabled:
            with reg.CreateKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
                reg.SetValueEx(key, RUN_NAME, 0, reg.REG_SZ, self.command)
        else:
            try:
                with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_SET_VALUE) as key:
                    reg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
        with reg.CreateKey(reg.HKEY_CURRENT_USER, STARTUP_KEY) as key:
            reg.SetValueEx(key, STARTUP_VALUE, 0, reg.REG_DWORD, 1)


class MacLogin:
    def __init__(self, path, executable):
        self.path = path
        self.executable = str(executable)

    def enabled(self):
        return self.path.is_file()

    def set_enabled(self, enabled):
        if enabled:
            if self.executable.startswith("/Volumes/") or "/AppTranslocation/" in self.executable:
                raise OSError("Move Home Inventory to Applications before enabling start at login.")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(self.path, plistlib.dumps({
                "Label": AGENT_LABEL,
                "ProgramArguments": [self.executable, "--background"],
                "RunAtLoad": True,
                "LimitLoadToSessionType": "Aqua",
            }))
        else:
            self.path.unlink(missing_ok=True)


def _on_mains():
    # SYSTEM_POWER_STATUS starts with four BYTEs followed by two DWORDs.
    status = (ctypes.c_ubyte * 12)()
    return bool(ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))) and status[0] == 1


class KeepAwake:
    def __init__(self):
        self.thread = None
        self.process = None
        self.stop_event = threading.Event()

    def set_enabled(self, enabled):
        self.stop()
        if not enabled:
            return
        if sys.platform == "win32":
            self.stop_event.clear()
            self.thread = threading.Thread(target=self._windows, name="keep-awake", daemon=True)
            self.thread.start()
        elif sys.platform == "darwin":
            self.process = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL)

    def _windows(self):
        execution_state = ctypes.windll.kernel32.SetThreadExecutionState
        execution_state.argtypes = [ctypes.c_uint]
        execution_state.restype = ctypes.c_uint
        try:
            while not self.stop_event.is_set():
                if not execution_state(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if _on_mains() else 0)):
                    log.warning("Could not set the system sleep preference")
                self.stop_event.wait(30)
        finally:
            execution_state(ES_CONTINUOUS)

    def stop(self):
        if self.thread:
            self.stop_event.set()
            self.thread.join()
            self.thread = None
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            self.process = None


class InstanceLock:
    """Hold the per-user lock through startup, setup and shutdown. The OS releases it on a crash."""
    def __init__(self, path):
        self.path = path
        self.file = None

    def acquire(self):
        file = self.path.open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            file.close()
            if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                return False
            raise
        self.file = file
        return True

    def close(self):
        if self.file:
            self.file.close()
            self.file = None


class DesktopListener:
    """WSGI wrapper mounted only on the desktop window's private listener."""
    def __init__(self, token, dispatch):
        self.token = token
        self.dispatch = dispatch
        self.app = None

    def __call__(self, environ, respond):
        command = COMMANDS.get(environ.get("PATH_INFO"))
        if command:
            token = environ.get("HTTP_X_DESKTOP_TOKEN", "").encode("utf-8")
            if (environ.get("inventory.remote") or environ.get("REMOTE_ADDR") not in ("127.0.0.1", "::1")
                    or not hmac.compare_digest(token, self.token.encode("ascii"))):
                respond("404 Not Found", [("Cache-Control", "no-store"), ("Content-Length", "0")])
            elif environ.get("REQUEST_METHOD") != "POST":
                respond("405 Method Not Allowed", [("Allow", "POST"), ("Content-Length", "0")])
            else:
                self.dispatch(command)
                respond("204 No Content", [("Cache-Control", "no-store")])
            return []
        if self.app is not None:
            return self.app(environ, respond)
        respond("503 Service Unavailable", [("Content-Length", "0")])
        return []


def signal_instance(state_file, command, timeout=10):
    """Wait for the owner to publish its control address. Never send its token through a proxy."""
    deadline = time.monotonic() + timeout
    while True:
        state = read_json(state_file)
        url, token = state.get("url"), state.get("token")
        match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})", url) if isinstance(url, str) else None
        if match and 0 < int(match[1]) < 65536 and isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
            connection = http.client.HTTPConnection("127.0.0.1", int(match[1]), timeout=1)
            try:
                connection.request("POST", f"/_desktop/{command}/", headers={"X-Desktop-Token": token})
                if connection.getresponse().status == 204:
                    return True
            except (OSError, http.client.HTTPException):
                pass
            finally:
                connection.close()
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)
