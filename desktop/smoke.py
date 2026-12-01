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
                for arguments in (["--background"], []):
                    subprocess.run([executable, *arguments], env=env, check=True, timeout=15)
                    if json.loads(running.read_bytes()) != record:
                        raise RuntimeError("Duplicate launch changed the hub instance")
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
    print("Bundled background startup, duplicate launches and clean IPC shutdown passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--upgrade-with", type=Path)
    args = parser.parse_args()
    smoke(str(args.executable.resolve()), args.native, args.upgrade_with)
