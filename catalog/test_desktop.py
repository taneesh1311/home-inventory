import http.client
import io
import json
import plistlib
import tempfile
import threading
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from wsgiref.simple_server import make_server

from django.test import RequestFactory, SimpleTestCase, override_settings

from desktop import background
from inventory_hub import cloud, updates


class Registry:
    HKEY_CURRENT_USER = object()
    KEY_SET_VALUE = object()
    REG_DWORD = object()
    REG_SZ = object()

    def __init__(self):
        self.values = {}

    def OpenKey(self, _root, key, *_access):
        if key not in self.values:
            raise FileNotFoundError(key)
        return nullcontext(self.values[key])

    def CreateKey(self, _root, key):
        return nullcontext(self.values.setdefault(key, {}))

    def QueryValueEx(self, key, name):
        if name not in key:
            raise FileNotFoundError(name)
        return key[name]

    def SetValueEx(self, key, name, _reserved, kind, value):
        key[name] = (value, kind)

    def DeleteValue(self, key, name):
        if name not in key:
            raise FileNotFoundError(name)
        del key[name]


class DesktopPreferencesTests(SimpleTestCase):
    def test_old_config_and_preferences_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            self.assertEqual(background.read_json(path), {})
            path.write_text('["not", "a", "mapping"]', encoding="utf-8")
            self.assertEqual(background.read_json(path), {})
            path.write_text('{"data_dir":', encoding="utf-8")
            self.assertEqual(background.read_json(path), {})
            path.write_text(json.dumps({"data_dir": folder, "other": "kept"}), encoding="utf-8")
            config = background.read_json(path)
            config["keep_awake"] = True
            config["start_at_login"] = False
            background.write_json(path, config)
            self.assertEqual(background.read_json(path), {
                "data_dir": folder, "other": "kept", "keep_awake": True, "start_at_login": False,
            })

    def test_run_key_default_toggle_opt_out_and_repair(self):
        registry = Registry()
        login = background.WindowsLogin(registry, r"C:\Program Files\Home Inventory.exe")
        login.initialize()
        self.assertTrue(login.enabled())
        self.assertEqual(registry.values[background.RUN_KEY][background.RUN_NAME],
                         (r'"C:\Program Files\Home Inventory.exe" --background', Registry.REG_SZ))
        login.set_enabled(False)
        login.set_enabled(False)
        login.initialize()  # The installer marker also prevents re-enabling startup after opt-out.
        self.assertFalse(login.enabled())
        login.set_enabled(True)
        moved = background.WindowsLogin(registry, r"C:\New Path\Home Inventory.exe")
        moved.initialize()
        self.assertEqual(registry.values[background.RUN_KEY][background.RUN_NAME][0],
                         r'"C:\New Path\Home Inventory.exe" --background')

    def test_launch_agent_program_arguments_and_removal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "LaunchAgents" / "com.homeinventory.desktop.plist"
            exe = "/Applications/Home Inventory.app/Contents/MacOS/Home Inventory"
            login = background.MacLogin(path, exe)
            self.assertFalse(login.enabled())
            login.set_enabled(True)
            self.assertTrue(login.enabled())
            self.assertEqual(plistlib.loads(path.read_bytes()), {
                "Label": "com.homeinventory.desktop", "ProgramArguments": [exe, "--background"],
                "RunAtLoad": True, "LimitLoadToSessionType": "Aqua",
            })
            login.set_enabled(False)
            self.assertFalse(login.enabled())
            login.set_enabled(False)


class DesktopInstanceTests(SimpleTestCase):
    token = "a" * 43

    def test_instance_lock_prevents_concurrent_ownership_and_can_be_reacquired(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "instance.lock"
            owner, copy = background.InstanceLock(path), background.InstanceLock(path)
            try:
                self.assertTrue(owner.acquire())
                self.assertFalse(copy.acquire())
                owner.close()
                self.assertTrue(copy.acquire())
            finally:
                owner.close()
                copy.close()

    def test_only_local_token_bearing_posts_dispatch_commands(self):
        dispatch = mock.Mock()
        listener = background.DesktopListener(self.token, dispatch)
        environ = {"PATH_INFO": "/_desktop/show/", "REMOTE_ADDR": "127.0.0.1",
                   "HTTP_X_DESKTOP_TOKEN": self.token, "REQUEST_METHOD": "POST"}

        def response(app=listener, **changes):
            respond = mock.Mock()
            list(app({**environ, **changes}, respond))
            return respond.call_args.args[0].split()[0]

        self.assertEqual(response(HTTP_X_DESKTOP_TOKEN=""), "404")
        self.assertEqual(response(HTTP_X_DESKTOP_TOKEN="bad"), "404")
        self.assertEqual(response(REMOTE_ADDR="192.0.2.12"), "404")
        self.assertEqual(response(**{"inventory.remote": True}), "404")
        self.assertEqual(response(cloud.remote_app(listener), HTTP_CF_CONNECTING_IP="127.0.0.1"), "404")
        self.assertEqual(response(REQUEST_METHOD="GET"), "405")
        dispatch.assert_not_called()
        self.assertEqual(response(), "204")
        dispatch.assert_called_once_with("show")

    def test_running_file_can_reach_the_private_listener_before_django_starts(self):
        dispatch = mock.Mock()
        listener = background.DesktopListener(self.token, dispatch)
        with make_server("127.0.0.1", 0, listener) as httpd, tempfile.TemporaryDirectory() as folder:
            worker = threading.Thread(target=httpd.serve_forever, daemon=True)
            worker.start()
            try:
                path = Path(folder) / "running.json"
                background.write_json(path, {"url": f"http://127.0.0.1:{httpd.server_port}", "token": self.token})
                self.assertTrue(background.signal_instance(path, "quit", timeout=2))
                dispatch.assert_called_once_with("quit")
            finally:
                httpd.shutdown()
                worker.join()


class DesktopUpdateTests(SimpleTestCase):
    def test_only_newer_stable_versions_from_the_fixed_repo(self):
        for tag, installed, flags, expected in [
            ("v1.10.0", "1.9.9", {}, "1.10.0"),
            ("1.2.0", "1.1.1", {}, "1.2.0"),
            ("v1.2.0", "1.2.0", {}, None),
            ("v1.1.1", "1.2.0", {}, None),
            ("v2.0.0-rc1", "1.2.0", {}, None),
            ("v2.0.0", "1.2.0", {"prerelease": True}, None),
            ("v2.0.0", "1.2.0", {"draft": True}, None),
            ("evil.example", "1.2.0", {}, None),
        ]:
            with self.subTest(tag=tag, installed=installed, flags=flags):
                data = {"tag_name": tag, "html_url": "https://example.invalid", **flags}
                with mock.patch("inventory_hub.updates.urllib.request.urlopen",
                                return_value=io.BytesIO(json.dumps(data).encode())) as fetch:
                    release = updates.check(current=installed)
                if expected:
                    self.assertEqual(release, updates.Release(expected, f"{updates.RELEASES}/tag/{tag}"))
                    self.assertTrue(fetch.call_args.args[0].get_header("User-agent"))
                    self.assertEqual(fetch.call_args.kwargs["timeout"], 5)
                else:
                    self.assertIsNone(release)

    @override_settings(INVENTORY_DESKTOP=True)
    def test_banner_is_for_desktop_admins(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(is_authenticated=True, is_staff=True, is_superuser=False)
        with mock.patch.object(updates, "available", updates.Release("1.3.0", updates.RELEASES)):
            self.assertIn("desktop_update", updates.context(request))
            with override_settings(INVENTORY_DESKTOP=False):
                self.assertEqual(updates.context(request), {})
            request.META["inventory.remote"] = True
            self.assertEqual(updates.context(request), {})
            request.META.pop("inventory.remote")
            request.META["REMOTE_ADDR"] = "192.0.2.12"
            self.assertEqual(updates.context(request), {})
            request.META["REMOTE_ADDR"] = "127.0.0.1"
            request.user.is_staff = False
            self.assertEqual(updates.context(request), {})


class DesktopTunnelShutdownTests(SimpleTestCase):
    def test_quit_during_cloudflared_start_terminates_the_child(self):
        spawning = threading.Event()
        allow_spawn = threading.Event()
        exited = threading.Event()
        child = mock.Mock()

        def stdout_until_exit():
            if exited.wait(5):
                yield ""

        child.stdout = stdout_until_exit()
        child.poll.return_value = None
        child.terminate.side_effect = exited.set

        def popen(*args, **kwargs):
            spawning.set()
            allow_spawn.wait(5)
            return child

        tunnel = cloud.Tunnel()
        stop = threading.Thread(target=tunnel.stop, daemon=True)
        with mock.patch.object(cloud, "cloudflared_path", return_value="cloudflared"), \
                mock.patch.object(cloud.subprocess, "Popen", side_effect=popen):
            tunnel.start("test-token")
            try:
                self.assertTrue(spawning.wait(5))
                stop.start()
                self.assertTrue(tunnel.stopping.wait(5))
            finally:
                allow_spawn.set()
                if stop.ident is not None:
                    stop.join(10)
                if stop.is_alive() or stop.ident is None:
                    exited.set()
            self.assertFalse(stop.is_alive())
            child.terminate.assert_called_once()
            self.assertFalse(tunnel.running)


class DesktopSetupTests(SimpleTestCase):
    def test_setup_handoff_preserves_existing_files_and_closes_listener(self):
        from desktop.launcher import Setup

        setup = Setup(lambda _: None)
        port = setup.server.server_port
        with tempfile.TemporaryDirectory() as folder:
            existing = Path(folder) / ".write-test"
            existing.write_text("existing household file")
            def submit():
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
                try:
                    connection.request("POST", "/api/finish", json.dumps({"folder": folder, "house": "Test"}),
                                       {"Origin": setup.origin, "X-Setup-Token": setup.token})
                    response = connection.getresponse()
                    return response.status, json.load(response)
                finally:
                    connection.close()

            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(submit)
                try:
                    self.assertTrue(setup.done.wait(5))
                    self.assertEqual(submit()[0], 409)
                    setup.app_url = "http://127.0.0.1:1234/"
                finally:
                    setup.close()
                self.assertEqual(pending.result(), (200, {"url": setup.app_url}))
                self.assertEqual(existing.read_text(), "existing household file")
                self.assertEqual(setup.server.fileno(), -1)

    def test_setup_api_requires_the_wizard_capability(self):
        from desktop.launcher import Setup
        setup = Setup(lambda _: None)
        self.addCleanup(setup.close)
        conn = http.client.HTTPConnection("127.0.0.1", setup.server.server_port, timeout=2)
        self.addCleanup(conn.close)
        conn.request("GET", "/api/defaults")
        self.assertEqual(conn.getresponse().status, 403)

    def test_failed_save_keeps_previous_in_memory_preferences(self):
        from desktop.launcher import DesktopHub
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            hub = DesktopHub(folder, hidden=False, browser=True)
            hub.save_config(data_dir=directory)
            with mock.patch.object(background, "write_json", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    hub.save_config(keep_awake=True)
            self.assertEqual(hub.config, {"data_dir": directory})
            self.assertEqual(hub.config, background.read_json(hub.config_file))


class DesktopRestoreTests(SimpleTestCase):
    """The wizard's Restore a backup path: checked fingerprints, a new empty folder, then the normal handoff."""

    def make_backup(self, folder, tamper=False):
        import hashlib
        import zipfile
        db = b"SQLite format 3\x00 test"
        doc = b"%PDF-1.4 invoice"
        manifest = {"inventory.sqlite3": hashlib.sha256(db).hexdigest(),
                    "Documents/ab/abcd.pdf": hashlib.sha256(doc).hexdigest()}
        archive = Path(folder) / "inventory-20261207T020000Z.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("manifest.json", json.dumps(manifest))
            z.writestr("inventory.sqlite3", db)
            z.writestr("Documents/ab/abcd.pdf", doc + (b"!" if tamper else b""))
        return archive

    def test_restore_unpacks_into_a_new_folder_and_finishes_setup(self):
        from desktop.launcher import Setup
        setup = Setup(lambda _: None)
        self.addCleanup(setup.close)
        with tempfile.TemporaryDirectory() as folder:
            archive = self.make_backup(folder)
            target = Path(folder) / "Restored"
            with mock.patch("inventory_hub.folders.folder_warning", return_value=""):
                setup.restore({"backup": str(archive), "folder": str(target)})
            self.assertTrue(setup.done.is_set())
            self.assertEqual(setup.result, target.resolve())
            self.assertTrue((target / "inventory.sqlite3").is_file())
            self.assertEqual((target / "Documents/ab/abcd.pdf").read_bytes(), b"%PDF-1.4 invoice")
            self.assertTrue((target / "Backups").is_dir())

    def test_restore_refuses_damaged_backups_and_folders_in_use(self):
        from desktop.launcher import Setup
        setup = Setup(lambda _: None)
        self.addCleanup(setup.close)
        with tempfile.TemporaryDirectory() as folder, mock.patch("inventory_hub.folders.folder_warning", return_value=""):
            damaged = self.make_backup(folder, tamper=True)
            with self.assertRaisesRegex(ValueError, "couldn't be restored"):
                setup.restore({"backup": str(damaged), "folder": str(Path(folder) / "new")})
            used = Path(folder) / "used"
            used.mkdir()
            (used / "inventory.sqlite3").write_text("household data")
            with self.assertRaisesRegex(ValueError, "already has files"):
                setup.restore({"backup": str(damaged), "folder": str(used)})
            not_zip = Path(folder) / "notes.txt"
            not_zip.write_text("hello")
            with self.assertRaisesRegex(ValueError, "isn't a YourInventory backup"):
                setup.restore({"backup": str(not_zip), "folder": str(Path(folder) / "new")})
            self.assertFalse(setup.done.is_set())
            self.assertEqual((used / "inventory.sqlite3").read_text(), "household data")


class DesktopLogTests(SimpleTestCase):
    def test_windowed_output_and_hub_logs_share_rotation(self):
        import logging
        from logging.handlers import RotatingFileHandler
        from desktop.launcher import WindowLogStream

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "app.log"
            handler = RotatingFileHandler(path, maxBytes=64, backupCount=2, encoding="utf-8")
            try:
                stream = WindowLogStream(handler, logging.ERROR)
                for number in range(15):
                    print(f"diagnostic from native window {number}", file=stream)
                self.assertIn("14", path.read_text(encoding="utf-8"))
                self.assertEqual(len(list(path.parent.glob("app.log*"))), 3)
            finally:
                handler.close()
