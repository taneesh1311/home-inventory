import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, override_settings

from inventory_hub import folders
from inventory_hub.server import copy_latest_backup, read_hub, write_hub


class FolderChoice(SimpleTestCase):
    def test_default_is_yourinventory_in_the_home_folder(self):
        self.assertEqual(folders.default_folder(), Path.home() / "YourInventory")

    def test_synced_folders_are_named_in_the_warning(self):
        for path, service in (("C:/Users/sam/OneDrive/YourInventory", "OneDrive"),
                              ("/Users/sam/Library/Mobile Documents/com~apple~CloudDocs/Inv", "iCloud Drive"),
                              ("/Users/sam/Dropbox/YourInventory", "Dropbox"),
                              ("/Users/sam/Library/CloudStorage/GoogleDrive-sam/My Drive/x", "Google Drive")):
            with self.subTest(path):
                warning = folders.folder_warning(path)
                self.assertIn(f"synced by {service}", warning)
                self.assertIn("backup copies", warning)

    def test_onedrive_moved_documents_are_caught_through_the_environment(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.dict("os.environ", {"OneDrive": root}):
            self.assertIn("OneDrive", folders.folder_warning(Path(root) / "Docs" / "Inventory"))

    def test_network_and_removable_drives(self):
        self.assertIn("network drive", folders.folder_warning("\\\\nas\\share\\YourInventory"))
        # The Mac/Linux rule, checked on every platform (Windows asks GetDriveTypeW instead).
        with mock.patch.object(folders.os, "name", "posix"), \
                mock.patch.object(folders, "_is_system_volume", return_value=False):
            self.assertEqual(folders.drive_kind("/Volumes/USB/YourInventory"), "removable")

    def test_own_disk_is_fine(self):
        self.assertEqual(folders.folder_warning(Path.home() / "YourInventory"), "")


class BackupCopies(SimpleTestCase):
    def test_newest_backup_is_copied_and_only_14_of_ours_are_kept(self):
        with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory() as usb:
            data, usb = Path(data), Path(usb)
            backups = data / "Backups"
            backups.mkdir()
            for day in range(1, 17):
                (usb / f"inventory-202611{day:02d}T020000Z.zip").write_text("old")
            (usb / "holiday photos.zip").write_text("not ours")
            (backups / "inventory-20261203T020000Z.zip").write_text("today")
            write_hub(data, {**read_hub(data), "backup_copy": str(usb)})
            with override_settings(DATA=data):
                copy = copy_latest_backup(backups)
            self.assertEqual(copy.read_text(), "today")
            ours = sorted(usb.glob("inventory-*.zip"))
            self.assertEqual(len(ours), 14)
            self.assertEqual(ours[-1].name, "inventory-20261203T020000Z.zip")
            self.assertTrue((usb / "holiday photos.zip").exists())

    def test_missing_drive_is_logged_not_fatal(self):
        with tempfile.TemporaryDirectory() as data:
            data = Path(data)
            (data / "Backups").mkdir()
            (data / "Backups" / "inventory-20261203T020000Z.zip").write_text("today")
            write_hub(data, {**read_hub(data), "backup_copy": "/nonexistent-drive/backups"})
            with override_settings(DATA=data), mock.patch("inventory_hub.folders.Path.mkdir", side_effect=OSError("gone")), \
                    self.assertLogs("inventory.hub", "ERROR"):
                self.assertIsNone(copy_latest_backup(data / "Backups"))


class SetupFolderStep(SimpleTestCase):
    def test_finish_needs_a_tick_for_a_risky_folder_and_saves_the_backup_place(self):
        from desktop.launcher import Setup
        setup = Setup(lambda _: None)
        self.addCleanup(setup.close)
        with tempfile.TemporaryDirectory() as root:
            inventory, usb = Path(root) / "Dropbox" / "YourInventory", Path(root) / "usb"
            with self.assertRaisesRegex(ValueError, "synced by Dropbox"):
                setup.finish({"folder": str(inventory), "house": "Test"})
            with self.assertRaisesRegex(ValueError, "outside the inventory folder"):
                setup.finish({"folder": str(inventory), "house": "Test", "accept_risk": True,
                              "backup_copy": str(inventory / "copies")})
            setup.finish({"folder": str(inventory), "house": "Test", "accept_risk": True, "backup_copy": str(usb)})
            self.assertEqual(read_hub(inventory)["backup_copy"], str(usb))


class JoinAnExistingHub(SimpleTestCase):
    def serve(self, info):
        import json, threading
        from wsgiref.simple_server import make_server, WSGIRequestHandler

        class Quiet(WSGIRequestHandler):
            def log_message(self, *args):
                pass

        def app(environ, respond):
            if environ["PATH_INFO"] != "/api/hub/info":
                respond("404 Not Found", [])
                return [b""]
            respond("200 OK", [("Content-Type", "application/json")])
            return [json.dumps(info).encode()]
        server = make_server("127.0.0.1", 0, app, handler_class=Quiet)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return f"127.0.0.1:{server.server_port}"

    def test_addresses_are_tidied(self):
        from desktop.launcher import hub_address
        self.assertEqual(hub_address("192.168.1.50"), "http://192.168.1.50:8381")
        self.assertEqual(hub_address("http://nas.local:8000/inventory/"), "http://nas.local:8000")
        self.assertEqual(hub_address("https://home.example"), "https://home.example")
        with self.assertRaisesRegex(ValueError, "Type the hub"):
            hub_address("  ")

    def test_join_remembers_a_real_hub_only(self):
        from desktop.launcher import Setup
        good = self.serve({"app": "home-inventory", "id": "abc", "name": "Smith Inventory", "onboarded": True})
        other = self.serve({"app": "something-else"})
        fresh = self.serve({"app": "home-inventory", "id": "new", "name": "x", "onboarded": False})
        setup = Setup(lambda _: None)
        self.addCleanup(setup.close)
        with self.assertRaisesRegex(ValueError, "not a YourInventory hub"):
            setup.join({"address": other})
        with self.assertRaisesRegex(ValueError, "isn't set up yet"):
            setup.join({"address": fresh})
        with self.assertRaisesRegex(ValueError, "Couldn't reach"):
            setup.join({"address": "127.0.0.1:9"})
        self.assertFalse(setup.done.is_set())
        setup.join({"address": good})
        self.assertTrue(setup.done.is_set())
        self.assertEqual(setup.remote, {"url": f"http://{good}", "name": "Smith Inventory", "id": "abc"})
        self.assertIsNone(setup.result)

    def test_joined_computer_opens_the_remote_hub_without_starting_one(self):
        from desktop import launcher
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(launcher, "start_django") as start:
            folder = Path(directory)
            first = launcher.DesktopHub(folder, hidden=False, browser=True)
            first.save_config(remote_hub={"url": "http://192.168.1.50:8381", "name": "Smith Inventory", "id": "abc"})
            hub = launcher.DesktopHub(folder, hidden=False, browser=True)
            hub.boot()
            self.assertEqual(hub.commands.get_nowait(), "ready")
            self.assertEqual(hub.enter, "http://192.168.1.50:8381/")
            start.assert_not_called()
            hub.ready = True
            commands = [entry[1] for entry in hub.entries()]
            self.assertNotIn("folder", commands)
            self.assertNotIn("awake", commands)
            self.assertIn("devices", commands)
