import secrets
import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Activity, Item


class PeopleAndActivity(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        override = override_settings(DATA=Path(temp.name))
        override.enable()
        self.addCleanup(override.disable)
        User = get_user_model()
        self.root = User.objects.create_superuser("admin", first_name="Admin")
        self.admin = User.objects.create_user("alex", first_name="Alex", is_staff=True)
        self.member = User.objects.create_user("sam", first_name="Sam")

    def test_only_admins_see_people_and_activity(self):
        self.client.force_login(self.member)
        for url in ("/people/", "/activity/", f"/people/{self.admin.pk}/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertNotContains(self.client.get("/inventory/"), 'href="/people/"')
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/inventory/"), 'href="/people/"')
        for url in ("/people/", "/activity/", f"/people/{self.member.pk}/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_add_person_set_password_and_sign_in(self):
        self.client.force_login(self.admin)
        res = self.client.post("/people/", {"name": "Jordan", "username": "Jordan", "role": "admin"})
        self.assertRedirects(res, "/people/")
        dad = get_user_model().objects.get(username="jordan")
        self.assertTrue(dad.is_staff)
        self.assertFalse(dad.is_superuser)
        self.assertFalse(dad.has_usable_password())
        self.assertContains(self.client.get("/people/"), "No password yet")
        # Duplicate usernames are refused, whatever the case.
        self.assertContains(self.client.post("/people/", {"name": "X", "username": "JORDAN", "role": "user"}), "already has this username")
        password = secrets.token_urlsafe(16)
        self.assertContains(self.client.post(f"/people/{dad.pk}/", {"op": "password", "password1": "short", "password2": "short"}), "too short")
        self.client.post(f"/people/{dad.pk}/", {"op": "password", "password1": password, "password2": password})
        self.client.logout()
        # A phone's automatic capital letter still signs in.
        res = self.client.post("/login/", {"username": "Jordan", "password": password})
        self.assertEqual(res.status_code, 302)
        entry = Activity.objects.filter(action="Set password").get()
        self.assertEqual(entry.who, "Alex")
        self.assertNotIn(password, str(entry.changes))

    def test_admins_cannot_change_the_super_admin_or_their_own_role(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(f"/people/{self.root.pk}/").status_code, 404)
        self.client.post(f"/people/{self.admin.pk}/", {"op": "details", "name": "Alex", "role": "user"})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_staff)
        self.client.post(f"/people/{self.member.pk}/", {"op": "details", "name": "Mum", "role": "admin"})
        self.member.refresh_from_db()
        self.assertEqual((self.member.first_name, self.member.is_staff), ("Mum", True))
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(f"/people/{self.root.pk}/").status_code, 200)

    def test_turning_off_sign_in_signs_them_out(self):
        other = self.client_class()
        other.force_login(self.member)
        self.assertEqual(other.get("/inventory/").status_code, 200)
        self.client.force_login(self.admin)
        self.client.post(f"/people/{self.member.pk}/", {"op": "disable"})
        self.assertEqual(other.get("/inventory/").status_code, 302)
        # Nobody can turn off their own sign-in.
        self.client.post(f"/people/{self.admin.pk}/", {"op": "disable"})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_log_records_who_changed_what(self):
        self.client.force_login(self.member)
        self.client.post("/items/new/", {"name": "Kettle", "room": "Kitchen", "collections": "Kitchen essentials",
                                         "status": "In use", "warranty_notice": 30, "service_notice": 14})
        kettle = Item.objects.get(name="Kettle")
        self.client.post(f"/items/{kettle.pk}/edit/", {"name": "Kettle", "room": "Kitchen", "cost": "24.99", "currency": "GBP",
                                                       "collections": "Kitchen essentials", "service_notice": 14})
        actions = list(Activity.objects.filter(user=self.member).values_list("action", flat=True))
        self.assertIn("Created", actions)
        self.assertIn("Added group", actions)
        changed = Activity.objects.get(user=self.member, action="Changed", target_type="item")
        self.assertEqual(changed.who, "Sam")
        self.assertEqual(changed.changes["Cost"], ["", "24.99"])
        self.assertEqual(changed.target_url, f"/items/{kettle.pk}/")
        # Changes made outside a signed-in request, such as the document worker, are not logged.
        before = Activity.objects.count()
        Item.objects.filter(pk=kettle.pk).first().save()
        self.assertEqual(Activity.objects.count(), before)
        # Admins can read the log; it shows who, what and the change.
        self.client.force_login(self.admin)
        page = self.client.get("/activity/", {"who": self.member.pk}).content.decode()
        self.assertIn("Sam", page)
        self.assertIn("24.99", page)

    def test_repeated_failed_sign_ins_are_refused_for_a_while(self):
        password = secrets.token_urlsafe(16)
        self.member.set_password(password)
        self.member.save()
        for _ in range(10):
            self.client.post("/login/", {"username": "sam", "password": secrets.token_urlsafe(8)})
        # Even the right password is refused until the window passes, and nothing more is logged.
        res = self.client.post("/login/", {"username": "Sam", "password": password})
        self.assertContains(res, "Too many failed sign-ins")
        self.assertEqual(Activity.objects.filter(action="Sign-in failed").count(), 10)
        Activity.objects.filter(action="Sign-in failed").update(at=timezone.now() - timedelta(minutes=16))
        self.assertEqual(self.client.post("/login/", {"username": "sam", "password": password}).status_code, 302)

    def test_logged_address_cannot_be_faked_from_the_network(self):
        self.client.force_login(self.admin)
        # A device on the LAN sending its own X-Forwarded-For is logged at its real address.
        self.client.post(f"/people/{self.member.pk}/", {"op": "details", "name": "Mum"},
                         REMOTE_ADDR="10.0.0.80", HTTP_X_FORWARDED_FOR="10.9.9.9")
        self.assertEqual(Activity.objects.latest("pk").ip, "10.0.0.80")
        # The HTTPS proxy, on the containers' network, passes on the real client.
        self.client.post(f"/people/{self.member.pk}/", {"op": "details", "name": "Sam"},
                         REMOTE_ADDR="172.18.0.5", HTTP_X_FORWARDED_FOR="10.9.9.9, 10.0.0.81")
        self.assertEqual(Activity.objects.latest("pk").ip, "10.0.0.81")

    def test_incomplete_service_entry_returns_to_the_item_with_the_reason(self):
        self.client.force_login(self.member)
        kettle = Item.create_asset(name="Kettle")
        res = self.client.post(f"/items/{kettle.pk}/actions/service/", {"date": "", "description": ""}, follow=True)
        self.assertRedirects(res, f"/items/{kettle.pk}/")
        self.assertContains(res, "The service entry was not saved.")
        self.assertFalse(kettle.events.exists())

    def test_weak_passwords_are_refused(self):
        self.client.force_login(self.admin)
        for weak in ("123456789012", "password1234"):
            res = self.client.post(f"/people/{self.member.pk}/", {"op": "password", "password1": weak, "password2": weak})
            self.assertFalse(get_user_model().objects.get(pk=self.member.pk).has_usable_password(), weak)
            self.assertContains(res, "errorlist")

    def test_failed_sign_in_is_logged_without_the_password(self):
        attempt = secrets.token_urlsafe(16)
        self.client.post("/login/", {"username": "sam", "password": attempt})
        entry = Activity.objects.get(action="Sign-in failed")
        self.assertEqual(entry.who, "sam")
        self.assertNotIn(attempt, str(entry.changes) + entry.target_label)
