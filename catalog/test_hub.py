import json
import secrets
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from . import onboarding

PASSWORD = "correct horse battery 42"


class HubTestCase(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        override = override_settings(DATA=self.data)
        override.enable()
        self.addCleanup(override.disable)
        onboarding.reset()
        self.addCleanup(onboarding.reset)


class Onboarding(HubTestCase):
    def test_new_hub_leads_every_page_to_onboarding_until_the_owner_exists(self):
        for url in ("/", "/inventory/", "/login/", "/items/new/"):
            self.assertRedirects(self.client.get(url), "/onboarding/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/api/hub/info").status_code, 200)
        weak = self.client.post("/onboarding/", {"house": "Smith", "name": "Alex", "username": "alex",
                                                 "password1": "short", "password2": "short"})
        self.assertContains(weak, "This password is too short")
        response = self.client.post("/onboarding/", {"house": "Smith", "name": "Alex", "username": "Alex",
                                                     "password1": PASSWORD, "password2": PASSWORD})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        owner = get_user_model().objects.get()
        self.assertTrue(owner.is_superuser)
        self.assertEqual(owner.username, "alex")
        self.assertContains(self.client.get("/inventory/"), "Smith Inventory")
        # Done once: the page now just goes home and nobody else can claim the hub.
        self.client.logout()
        self.assertRedirects(self.client.get("/onboarding/"), "/", fetch_redirect_response=False)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_hub_info_is_public_and_says_whether_it_is_set_up(self):
        info = json.loads(self.client.get("/api/hub/info").content)
        self.assertEqual(info["app"], "home-inventory")
        self.assertFalse(info["onboarded"])
        self.assertEqual(len(info["id"]), 32)
        self.assertEqual(info["id"], json.loads(self.client.get("/api/hub/info").content)["id"])
        get_user_model().objects.create_superuser("owner", password=PASSWORD)
        onboarding.reset()
        response = self.client.get("/api/hub/info")
        self.assertTrue(json.loads(response.content)["onboarded"])
        # Web pages can't read it; the phone app reads it natively.
        self.assertFalse(response.has_header("Access-Control-Allow-Origin"))

    def test_onboarding_cannot_create_a_second_owner(self):
        self.client.get("/onboarding/")  # the page was open before someone else finished
        get_user_model().objects.create_superuser("first", password=PASSWORD)
        response = self.client.post("/onboarding/", {"house": "X", "name": "Y", "username": "second",
                                                     "password1": PASSWORD, "password2": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(get_user_model().objects.values_list("username", flat=True)), ["first"])


@override_settings(INVENTORY_LOCAL_HOSTS=True, INVENTORY_EXTRA_HOSTS=["inventory.example.com"], ALLOWED_HOSTS=["*"])
class LocalHostNames(HubTestCase):
    def test_home_network_names_work_and_public_names_do_not(self):
        for host in ("192.168.1.50:8381", "[fe80::1]:8381", "localhost", "smith-inventory.local:8381", "nas:8381",
                     "inventory.example.com"):
            self.assertEqual(self.client.get("/api/hub/info", HTTP_HOST=host).status_code, 200, host)
        for host in ("attacker.example.net", "192.168.1.50.nip.io:8381", "evil.com"):
            self.assertEqual(self.client.get("/api/hub/info", HTTP_HOST=host).status_code, 400, host)


TOKEN = secrets.token_urlsafe(32)


@override_settings(INVENTORY_DESKTOP=True, INVENTORY_DESKTOP_TOKEN=TOKEN)
class DesktopDevices(HubTestCase):
    def enter(self):
        self.client.get(f"/_desktop/enter/?t={TOKEN}")
        return get_user_model().objects.get()

    def test_launch_token_only_works_from_this_computer(self):
        self.assertEqual(self.client.get(f"/_desktop/enter/?t={TOKEN}", REMOTE_ADDR="192.168.1.20").status_code, 404)
        self.assertFalse(get_user_model().objects.exists())

    def test_turning_on_devices_needs_a_password_then_shows_people_and_sign_out_to_phones(self):
        owner = self.enter()
        self.assertContains(self.client.get("/settings/devices/"), "First, choose a password")
        with mock.patch("inventory_hub.runtime.controller") as controller:
            refused = self.client.post("/settings/devices/", {"op": "on"})
            self.assertContains(refused, "Choose a password first")
            controller.start.assert_not_called()
            response = self.client.post("/settings/devices/", {"op": "on", "password1": PASSWORD, "password2": PASSWORD})
            self.assertRedirects(response, "/settings/devices/", fetch_redirect_response=False)
            controller.start.assert_called_once()
            controller.urls.return_value = ["http://smith-inventory.local:8381"]
            page = self.client.get("/settings/devices/")
        self.assertContains(page, "Phones on your Wi-Fi can connect")
        self.assertContains(page, "smith-inventory.local")
        owner.refresh_from_db()
        self.assertTrue(owner.check_password(PASSWORD))
        self.assertTrue(json.loads((self.data / "hub.json").read_text())["lan"])
        # The app window keeps its look; a phone on the network gets People and Sign out.
        self.assertNotContains(self.client.get("/inventory/"), 'action="/logout/"')
        self.assertContains(self.client.get("/inventory/"), 'href="/people/"')
        phone = self.client_class()
        self.assertContains(phone.get("/login/", REMOTE_ADDR="192.168.1.20"), "Sign in")
        phone.force_login(owner)
        self.assertContains(phone.get("/inventory/", REMOTE_ADDR="192.168.1.20"), 'action="/logout/"')
        # A phone signed in as the owner can see the page but not switch access off (or on).
        with mock.patch("inventory_hub.runtime.controller") as controller:
            controller.urls.return_value = ["http://smith-inventory.local:8381"]
            refused = phone.post("/settings/devices/", {"op": "off"}, REMOTE_ADDR="192.168.1.20")
            self.assertContains(refused, "from the app on this computer")
            controller.stop.assert_not_called()
            self.client.post("/settings/devices/", {"op": "off"})
            controller.stop.assert_called_once()
        self.assertFalse(json.loads((self.data / "hub.json").read_text())["lan"])

    @override_settings(INVENTORY_DESKTOP=False, ALLOWED_HOSTS=["*"])
    def test_always_on_hub_shows_how_to_connect_without_an_off_switch(self):
        get_user_model().objects.create_superuser("owner", password=PASSWORD)
        self.client.login(username="owner", password=PASSWORD)
        with mock.patch("inventory_hub.runtime.lan_urls", return_value=["http://172.17.0.2:8381"]):
            page = self.client.get("/settings/devices/", HTTP_HOST="192.168.1.50:8381")
        self.assertContains(page, "http://192.168.1.50:8381")  # the address this browser is using comes first
        self.assertContains(page, "QR code for the phone app")
        self.assertNotContains(page, "Stop phones connecting")

    def test_hub_info_logo_is_the_household_mark_in_its_colour(self):
        from . import branding
        from django.conf import settings
        branding.save(settings.DATA, {**branding.load(settings.DATA), "accent": "#7B4B94"})
        logo = json.loads(self.client.get("/api/hub/info").content)["logo"]
        self.assertTrue(logo.startswith("/brand/mark.svg"))
        mark = self.client.get(logo)
        self.assertEqual(mark["Content-Type"], "image/svg+xml")
        self.assertIn(b"<svg", mark.content)
