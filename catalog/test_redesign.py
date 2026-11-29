from io import BytesIO

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.test import TestCase, override_settings
from PIL import Image
import zxingcpp

from .labels import render_label
from .models import Document, Event, Item, Relation


class RedesignTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("owner", password="test-only-owner")

    @override_settings(SESSION_COOKIE_SECURE=True)
    def test_login_returns_to_item_and_remembers_only_when_requested(self):
        for remember in (True, False):
            with self.subTest(remember=remember):
                data = {"username": "owner", "password": "test-only-owner", "next": "/items/21000001/"}
                if remember:
                    data["remember"] = "on"
                response = self.client.post("/login/", data, secure=True)
                self.assertEqual(response.url, data["next"])
                self.assertEqual(self.client.session.get_expire_at_browser_close(), not remember)
                self.assertTrue(response.cookies["sessionid"]["secure"])
                self.client.logout()

    def test_sort_filters_chips_and_private_pages(self):
        self.client.force_login(self.owner)
        for name in ("Beta", "Alpha"):
            Item.create_asset(name=name, category="Audio")
        response = self.client.get("/inventory/", {"category":"Audio", "sort":"-name"})
        self.assertEqual([item.name for item in response.context["items"]], ["Beta","Alpha"])
        self.assertContains(response, "Remove Audio filter")
        self.assertIn("no-store", response["Cache-Control"])

    def test_detail_queries_stay_constant_as_history_and_relations_grow(self):
        self.client.force_login(self.owner)
        item = Item.create_asset(name="Toolbox")
        counts = []
        for index in range(4):
            part = Item.create_asset(name=f"Tool {index}")
            photo = Document.objects.create(name=part.name, kind="Photo", digest=str(index))
            item.documents.add(photo)
            Relation.objects.create(source=item, target=part, kind="accessory")
            Event.objects.create(item=item, kind="Service", document=photo)
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(f"/items/{item.pk}/")
            self.assertContains(response, part.name)
            counts.append(len(queries))
        self.assertEqual(len(set(counts)), 1)
        listing = self.client.get("/inventory/")
        first_photo = item.documents.order_by("-pk").first()  # the newest photo is the main one
        self.assertContains(listing, f"/documents/{first_photo.pk}/files/0/")

    def test_url_label_keeps_print_size(self):
        image = Image.open(BytesIO(render_label("00000012","https://inventory.example.com")))
        self.assertEqual(image.size,(236,236))
        self.assertEqual(zxingcpp.read_barcode(image.convert("L")).text,
                         "HTTPS://INVENTORY.EXAMPLE.COM/00000012")


class EchoUiTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("owner", password="test-only-owner"))

    def test_item_form_lists_existing_groups_for_the_picker(self):
        from .models import Collection
        for name in ("Tools", "Garden"):
            Item.create_asset(name=f"{name} item").groups.add(Collection.objects.create(name=name))
        Collection.objects.create(name="Empty")  # holds nothing, so it is not offered
        response = self.client.get("/items/new/")
        self.assertContains(response, 'data-groups="Garden,Tools"')

    def test_dashboard_charts_value_by_group_only_when_there_are_prices(self):
        from decimal import Decimal
        from .models import Collection
        self.assertNotContains(self.client.get("/dashboard/"), "data-chart")
        item = Item.create_asset(name="Drill", cost=Decimal("99.60"))
        item.groups.add(Collection.objects.create(name="Tools"))
        self.assertContains(self.client.get("/dashboard/"), 'data-chart="[[&quot;Tools&quot;, 100]]"')

    def test_pages_use_brand_assets_and_keep_scan_and_sign_out(self):
        response = self.client.get("/inventory/")
        for text in ('href="/manifest.webmanifest"', "catalog/brand/apple-touch-icon.png",
                     'href="/scan/"', 'action="/logout/"', "Yewberry Inventory"):
            self.assertContains(response, text)
        self.assertContains(self.client.get("/sw.js"), "brand/manifest.webmanifest")
