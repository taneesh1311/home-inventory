import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from .models import Item


class WelcomeSteps(TestCase):
    """A new, empty inventory shows first steps; they go away once something has been added."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        override = override_settings(DATA=Path(temp.name))
        override.enable()
        self.addCleanup(override.disable)
        User = get_user_model()
        self.owner = User.objects.create_superuser("owner")
        self.member = User.objects.create_user("member")

    def test_owner_sees_add_item_phone_and_data_steps(self):
        self.client.force_login(self.owner)
        page = self.client.get("/inventory/").content.decode()
        self.assertIn("Add your first item", page)
        self.assertIn("Connect your phone", page)
        self.assertIn("Know where your data is", page)

    def test_members_only_see_how_to_add_an_item(self):
        self.client.force_login(self.member)
        page = self.client.get("/inventory/").content.decode()
        self.assertIn("Add your first item", page)
        self.assertNotIn("Connect your phone", page)

    def test_steps_go_away_after_the_first_item(self):
        Item.objects.create(code="10000001", name="Boiler")
        self.client.force_login(self.owner)
        page = self.client.get("/inventory/").content.decode()
        self.assertNotIn("welcome-title", page)
