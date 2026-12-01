"""Smoke-test an already-built desktop executable using disposable local data."""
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


def smoke(executable):
    backend = ("import pystray._win32, webview.platforms.winforms" if os.name == "nt" else
               "import AppKit, webview.platforms.cocoa")
    subprocess.run([executable, "-X", "utf8", "-c",
                    f"{backend}; import desktop.tray, zeroconf, pypdfium2, zxingcpp, waitress, inventory_hub;"
                    " print('Bundle imports OK:', inventory_hub.VERSION)"],
                   stdout=subprocess.PIPE, check=True, timeout=35).stdout.decode().strip()
    print("Bundled native backend and hub imports passed", flush=True)

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        config = root / ("HomeInventory" if os.name == "nt" else "Library/Application Support/HomeInventory")
        config.mkdir(parents=True)
        data = root / "data"
        data.mkdir()
        (config / "config.json").write_text(json.dumps({"data_dir": str(data)}), encoding="utf-8")
        running = config / "running.json"
        env = {**os.environ, "APPDATA": folder, "HOME": folder, "INVENTORY_NO_BROWSER": "1"}
        with subprocess.Popen([executable, "--browser", "--background"], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                record = wait_for_hub(process, running)
                for arguments in (["--background"], []):
                    subprocess.run([executable, *arguments], env=env, check=True, timeout=15)
                    if json.loads(running.read_bytes()) != record:
                        raise RuntimeError("Duplicate launch changed the hub instance")
                subprocess.run([executable, "--quit"], env=env, check=True, timeout=45)
                if process.wait(timeout=10) != 0 or running.exists():
                    raise RuntimeError("The hub did not shut down cleanly")
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
    print("Bundled background startup, duplicate launches and clean IPC shutdown passed", flush=True)


if __name__ == "__main__":
    smoke(str(Path(sys.argv[1]).resolve()))
