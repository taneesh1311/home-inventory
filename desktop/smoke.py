"""Smoke-test an already-built desktop executable using disposable local data."""
import argparse
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse


def wait_for_hub(process, running_file):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline and process.poll() is None:
        if running_file.is_file():
            record = json.loads(running_file.read_bytes())
            port = urlparse(record["url"]).port
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                connection.request("GET", "/login/")
                if connection.getresponse().status == 200:
                    return record
            except (OSError, http.client.HTTPException):
                pass
            finally:
                connection.close()
        time.sleep(0.2)
    raise RuntimeError("The bundled desktop hub did not start")


def windows_hub_window(pid, visible):
    """Find the hub's WinForms window by PID; the title is household-configurable."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    candidates = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and bool(user32.IsWindowVisible(hwnd)) == visible:
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, name, len(name))
            if name.value.startswith("WindowsForms10.Window"):
                candidates.append(hwnd)
        return True

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        user32.EnumWindows(collect, 0)
        if candidates:
            return candidates[0]
        time.sleep(0.1)
    raise RuntimeError(f"Expected visibility {visible} for the existing inventory window")


def report(problem, log_path):
    """On CI, show why the smoke test failed as an annotation (job logs aren't always at hand)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    try:
        tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
    except OSError:
        tail = ["(no app.log)"]
    text = f"{type(problem).__name__}: {problem}\n" + "\n".join(tail)
    print("::error title=Smoke test::" + text.replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)


def smoke(executable, native=False, upgrade_with=None):
    backend = ("import pystray._win32, webview.platforms.winforms" if os.name == "nt" else
               "import AppKit, webview.platforms.cocoa")
    imports = subprocess.check_output([executable, "-X", "utf8", "-c",
                    f"{backend}; import desktop.tray, zeroconf, pypdfium2, zxingcpp, waitress, inventory_hub;"
                    " print('Bundle imports OK:', inventory_hub.VERSION)"],
                                      timeout=35, text=True)
    print(imports.strip(), flush=True)

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        config = root / ("HomeInventory" if os.name == "nt" else "Library/Application Support/HomeInventory")
        config.mkdir(parents=True)
        data = root / "data"
        data.mkdir()
        (config / "config.json").write_text(json.dumps({"data_dir": str(data)}), encoding="utf-8")
        running = config / "running.json"
        env = {**os.environ, "APPDATA": folder, "HOME": folder, "INVENTORY_NO_BROWSER": "1"}
        if native and os.name == "nt" and os.environ.get("GITHUB_ACTIONS") != "true":
            raise RuntimeError("Use a disposable Windows CI user for the native login registry test")
        if upgrade_with and not (native and os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"):
            raise ValueError("Installer upgrades require the disposable Windows CI profile")
        arguments = ["--background"] if native else ["--browser", "--background"]
        try:
            with subprocess.Popen([executable, *arguments], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
                try:
                    record = wait_for_hub(process, running)
                    if native:
                        log_path = config / "app.log"
                        deadline = time.monotonic() + 45
                        while "Desktop window is ready" not in log_path.read_text(encoding="utf-8", errors="replace"):
                            if process.poll() is not None or time.monotonic() >= deadline:
                                raise RuntimeError("Native window did not finish startup")
                            time.sleep(0.2)
                        if sys.platform == "darwin":
                            import plistlib
                            agent = root / "Library/LaunchAgents/com.homeinventory.desktop.plist"
                            assert plistlib.loads(agent.read_bytes())["ProgramArguments"] == [executable, "--background"]
                        print("Native window ready after hidden launch", flush=True)
                    native_windows = native and os.name == "nt"
                    if native_windows:
                        hwnd = windows_hub_window(record["pid"], visible=False)
                    for arguments in (["--background"], []):
                        subprocess.run([executable, *arguments], env=env, check=True, timeout=15)
                        if json.loads(running.read_bytes()) != record:
                            raise RuntimeError("Duplicate launch changed the hub instance")
                        if native_windows and windows_hub_window(record["pid"], visible=not arguments) != hwnd:
                            raise RuntimeError("Relaunch replaced the native window")
                    if native_windows:
                        import ctypes
                        from ctypes import wintypes
                        close = ctypes.windll.user32.PostMessageW
                        close.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                        if not close(hwnd, 0x0112, 0xF060, 0):  # WM_SYSCOMMAND, SC_CLOSE
                            raise ctypes.WinError()
                        if windows_hub_window(record["pid"], visible=False) != hwnd or wait_for_hub(process, running) != record:
                            raise RuntimeError("Closing the window did not preserve the running hub")
                        print("Installed window hides on Close and continues serving HTTP", flush=True)
                    if upgrade_with:
                        # The installer must find the hidden copy and wait for it before replacing files.
                        subprocess.run([upgrade_with, "/VERYSILENT", "/NORESTART",
                                        f"/DIR={Path(executable).parent}"], env=env, check=True, timeout=100)
                    else:
                        subprocess.run([executable, "--quit"], env=env, check=True, timeout=45)
                    if process.wait(timeout=10) != 0 or running.exists():
                        raise RuntimeError("The hub did not shut down cleanly")
                finally:
                    if process.poll() is None:
                        process.terminate()
                        process.wait(timeout=10)
        except BaseException as problem:
            report(problem, config / "app.log")
            raise
    print("Bundled background startup, duplicate launches and clean IPC shutdown passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--upgrade-with", type=Path)
    args = parser.parse_args()
    smoke(str(args.executable.resolve()), args.native, args.upgrade_with)
