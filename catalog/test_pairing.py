import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.utils import timezone

from . import pairing
from .models import PairedDevice, PairingCode
from .test_hub import PASSWORD, HubTestCase

APP = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 HomeInventoryApp/0.1"


class PairingTestCase(HubTestCase):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.owner = User.objects.create_superuser("owner", password=PASSWORD, first_name="Owner")
        self.member = User.objects.create_user("sam", password=PASSWORD, first_name="Sam")

    def pairing_code(self, person=None):
        self.client.force_login(self.owner)
        url = f"/people/{person.pk}/" if person else "/settings/devices/"
        response = self.client.post(url, {"op": "pair"})
        self.assertEqual(response.status_code, 200)
        code = re.search(r'class="code pair-code">([A-Z0-9]{4}-[A-Z0-9]{4})<', response.content.decode()).group(1)
        self.client.logout()
        return code


class PairWithCode(PairingTestCase):
    def test_code_pairs_once_and_the_phone_stays_signed_in(self):
        code = self.pairing_code(self.member)
        phone = self.client_class(HTTP_USER_AGENT=APP)
        response = phone.get("/pair/", {"code": code.lower().replace("-", " "), "device": "iPhone"})
        # In the app: hand the app its key for the saved copy, then come back to this hub.
        self.assertContains(response, 'location.replace("capacitor://localhost/?switch=1&linked=')
        self.assertContains(response, "next=http%3A%2F%2Ftestserver%2F")
        self.assertIn(pairing.COOKIE, response.cookies)
        device = PairedDevice.objects.get()
        self.assertEqual((device.user, device.name), (self.member, "iPhone"))
        self.assertNotIn(response.cookies[pairing.COOKIE].value, device.token_hash)
        # The session is lost (app closed, hub restarted): the device cookie signs it straight back in.
        phone.cookies.pop("sessionid")
        self.assertEqual(phone.get("/inventory/").status_code, 200)
        # The same code can't pair a second phone.
        other = self.client_class(HTTP_USER_AGENT=APP)
        self.assertEqual(other.get("/pair/", {"code": code}).status_code, 400)
        self.assertEqual(PairedDevice.objects.count(), 1)

    def test_expired_or_made_up_codes_do_nothing(self):
        code = self.pairing_code()
        PairingCode.objects.update(expires=timezone.now() - timedelta(seconds=1))
        for attempt in (code, "ABCD-EFGH", ""):
            response = self.client.get("/pair/", {"code": attempt})
            self.assertContains(response, "expired or was already used", status_code=400)
        self.assertFalse(PairedDevice.objects.exists())

    def test_devices_page_code_pairs_the_admin_who_made_it(self):
        code = self.pairing_code()
        self.assertRedirects(self.client.get("/pair/", {"code": code}), "/", fetch_redirect_response=False)
        self.assertEqual(PairedDevice.objects.get().user, self.owner)

    def test_only_admins_make_codes_for_other_people(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(f"/people/{self.owner.pk}/", {"op": "pair"}).status_code, 404)
        self.assertFalse(PairingCode.objects.exists())


class PairBySigningIn(PairingTestCase):
    def test_signing_in_inside_the_app_pairs_the_phone(self):
        phone = self.client_class(HTTP_USER_AGENT=APP)
        response = phone.post("/login/", {"username": "sam", "password": PASSWORD})
        self.assertContains(response, "linked=")
        self.assertIn(pairing.COOKIE, response.cookies)
        self.assertEqual(PairedDevice.objects.get().user, self.member)

    def test_signing_in_in_a_browser_does_not(self):
        self.client.post("/login/", {"username": "sam", "password": PASSWORD})
        self.assertFalse(PairedDevice.objects.exists())


class Unpairing(PairingTestCase):
    def paired_phone(self, person):
        phone = self.client_class(HTTP_USER_AGENT=APP)
        phone.post("/login/", {"username": person.username, "password": PASSWORD})
        return phone

    def assertSignedOut(self, phone):
        phone.cookies.pop("sessionid", None)
        self.assertEqual(phone.get("/inventory/").status_code, 302)

    def test_sign_out_on_the_phone_unpairs_it(self):
        phone = self.paired_phone(self.member)
        response = phone.post("/logout/")
        self.assertEqual(response.cookies[pairing.COOKIE].value, "")
        self.assertIsNotNone(PairedDevice.objects.get().revoked)
        self.assertSignedOut(phone)

    def test_admin_removes_a_phone(self):
        phone = self.paired_phone(self.member)
        device = PairedDevice.objects.get()
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(f"/people/{self.member.pk}/"), "Phones signed in")
        self.client.post(f"/people/{self.member.pk}/", {"op": "unpair", "device": device.pk})
        phone.cookies.pop("sessionid")
        self.assertSignedOut(phone)

    def test_new_password_or_turning_sign_in_off_signs_phones_out(self):
        for op in ({"op": "password", "password1": "a much longer secret 77", "password2": "a much longer secret 77"},
                   {"op": "disable"}):
            phone = self.paired_phone(self.member)
            self.client.force_login(self.owner)
            self.client.post(f"/people/{self.member.pk}/", op)
            self.assertSignedOut(phone)
            self.member.refresh_from_db()
            if not self.member.is_active:
                break
            self.member.set_password(PASSWORD)
            self.member.save()


class JoinedComputer(PairingTestCase):
    def test_desktop_app_joined_to_this_hub_is_paired_on_sign_in(self):
        computer = self.client_class(HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Edg/131 YourInventoryDesktop/1.2.0")
        computer.post("/login/", {"username": "sam", "password": PASSWORD})
        self.assertEqual(PairedDevice.objects.get().name, "Windows computer")


class SavedCopy(PairingTestCase):
    def app_key(self, person):
        from urllib.parse import parse_qs, urlsplit
        phone = self.client_class(HTTP_USER_AGENT=APP)
        page = phone.post("/login/", {"username": person.username, "password": PASSWORD}).content.decode()
        target = re.search(r'location.replace\("([^"]+)"\)', page).group(1)
        return phone, parse_qs(urlsplit(target).query)["key"][0]

    def test_paired_phone_reads_every_item_with_its_key(self):
        from .models import Item, Location
        Item.create_asset(name="Kettle", location=Location.objects.create(path="Kitchen"))
        Item.create_asset(name="Old radio", archived=True)
        phone, key = self.app_key(self.member)
        anonymous = self.client_class()
        response = anonymous.get("/api/snapshot", HTTP_AUTHORIZATION=f"Bearer {key}", HTTP_ORIGIN="capacitor://localhost")
        self.assertEqual(response["Access-Control-Allow-Origin"], "capacitor://localhost")
        data = response.json()
        self.assertEqual([(i["name"], i["location"]) for i in data["items"]], [("Kettle", "Kitchen")])
        self.assertEqual(data["for"], "Sam")

    def test_no_key_wrong_key_or_unpaired_phone_gets_nothing(self):
        phone, key = self.app_key(self.member)
        self.assertEqual(self.client.get("/api/snapshot").status_code, 401)
        self.assertEqual(self.client.get("/api/snapshot", HTTP_AUTHORIZATION="Bearer " + "x" * 43).status_code, 401)
        phone.post("/logout/")
        self.assertEqual(self.client.get("/api/snapshot", HTTP_AUTHORIZATION=f"Bearer {key}").status_code, 401)
        preflight = self.client.options("/api/snapshot", HTTP_ORIGIN="https://evil.example")
        self.assertNotIn("Access-Control-Allow-Origin", preflight)

    def test_phone_paired_before_saved_copies_gets_a_key(self):
        phone, _ = self.app_key(self.member)
        self.assertContains(phone.get("/pair/key/"), "linked=")
        self.assertRedirects(self.client.get("/pair/key/"), "/login/?next=/pair/key/", fetch_redirect_response=False)
