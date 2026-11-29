from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Item


class LabelStudioLinkTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("owner", password="test-only-owner")
        self.item = Item.create_asset(name="Drill", category="Tools")
        self.other = Item.create_asset(name="Saw", category="Tools")

    def studio_src(self):
        self.client.force_login(self.owner)
        response = self.client.get(f"/items/{self.item.pk}/")
        link = response.context["studio"]
        self.assertContains(response, "Send to Label Studio")
        self.assertTrue(link.startswith("label-studio://import?"))
        query = parse_qs(urlsplit(link).query)
        self.assertEqual(query["name"], [f"Topo-{self.item.pk}-20mm.svg"])
        self.client.logout()
        return query["src"][0]

    def test_signed_link_fetches_that_sticker_without_a_login(self):
        src = urlsplit(self.studio_src())
        response = self.client.get(src.path + "?" + src.query)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/svg+xml")
        self.assertNotIn("Content-Disposition", response)
        svg = response.content.decode()
        self.assertIn('width="20mm" height="20mm" viewBox="0 0 236 236"', svg)
        self.assertNotIn("<text", svg)  # letters are outlines, so they look the same on every computer
        self.assertNotIn("href", svg)   # nothing to fetch: the SVG is self-contained

    def test_token_is_bound_to_one_item_and_must_be_signed(self):
        token = parse_qs(urlsplit(self.studio_src()).query)["t"][0]
        for path in (f"/items/{self.other.pk}/label.svg?t={token}",
                     f"/items/{self.other.pk}/label.png?t={token}",
                     f"/items/{self.item.pk}/label.png?t={token}x",
                     f"/items/{self.item.pk}/label.png"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 302)

    def test_signed_in_download_still_saves_a_file(self):
        self.client.force_login(self.owner)
        response = self.client.get(f"/items/{self.item.pk}/label.png")
        self.assertIn("attachment", response["Content-Disposition"])
