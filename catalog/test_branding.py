import io
import json
import secrets
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from . import branding


def png(size=(600, 400), colour=(200, 40, 40, 255)):
    stream = io.BytesIO()
    Image.new("RGBA", size, colour).save(stream, format="PNG")
    return stream.getvalue()


class Branding(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        override = override_settings(DATA=self.data)
        override.enable()
        self.addCleanup(override.disable)
        User = get_user_model()
        self.admin = User.objects.create_superuser("admin")
        self.member = User.objects.create_user("member")

    def save(self, **values):
        base = {"house": "Ubery", "app_name": "", "accent": "#2B6CB0", "font": "serif", "sticker_base": ""}
        return self.client.post("/settings/branding/", {**base, **values})

    def test_defaults_are_yewberry_and_add_no_theme_css(self):
        self.client.force_login(self.member)
        page = self.client.get("/inventory/").content.decode()
        self.assertIn("Yewberry Inventory", page)
        self.assertNotIn("<style>", page)

    def test_only_admins_can_change_branding(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get("/settings/branding/").status_code, 404)
        self.assertEqual(self.save().status_code, 404)
        self.assertFalse((self.data / "branding.json").exists())

    def test_name_colour_font_and_logo_reach_every_page(self):
        self.client.force_login(self.admin)
        logo = SimpleUploadedFile("logo.png", png(), content_type="image/png")
        response = self.save(logo=logo)
        self.assertRedirects(response, "/settings/branding/")
        stored = json.loads((self.data / "branding.json").read_text())
        self.assertEqual(stored["app_name"], "Ubery Inventory")
        self.assertTrue(stored["logo"])
        page = self.client.get("/inventory/").content.decode()
        self.assertIn("<span>Ubery Inventory</span>", page)
        self.assertIn('data-house="Ubery"', page)
        self.assertIn("--font:Georgia", page)
        self.assertIn("<style>", page)
        self.assertIn('/brand/logo.png?v=', page)
        icon = self.client.get("/brand/icon-180.png")
        self.assertEqual(icon["Content-Type"], "image/png")
        with Image.open(io.BytesIO(b"".join(icon.streaming_content))) as image:
            self.assertEqual(image.size, (180, 180))
        manifest = json.loads(self.client.get("/manifest.webmanifest").content)
        self.assertEqual(manifest["name"], "Ubery Inventory")
        self.assertTrue(manifest["icons"][0]["src"].startswith("/brand/icon-192.png"))
        self.client.logout()
        self.assertContains(self.client.get("/login/"), "Ubery Inventory")

    def test_bad_input_is_refused(self):
        self.client.force_login(self.admin)
        self.assertContains(self.save(house="  "), "Enter your house or family name.")
        self.assertContains(self.save(accent="red;}body{"), "Choose a colour like")
        fake = SimpleUploadedFile("logo.png", b"<svg onload=alert(1)>", content_type="image/png")
        self.assertContains(self.save(logo=fake), "Choose a PNG, JPEG or WebP image.")
        self.assertFalse((self.data / "branding.json").exists())
        self.assertEqual(self.client.get("/brand/logo.png").status_code, 404)
        self.assertEqual(self.client.get("/brand/../branding.json").status_code, 404)

    def test_palette_keeps_text_readable(self):
        for accent in ("#FFE600", "#101010", "#2B6CB0", "#B4436C"):
            light, dark = branding.palette(accent)
            self.assertGreaterEqual(branding.contrast(light["--accent"], light["--surface"]), 4.5, accent)
            self.assertGreaterEqual(branding.contrast(light["--on-accent"], light["--accent"]), 4.5, accent)
            self.assertGreaterEqual(branding.contrast(dark["--accent"], dark["--surface"]), 4.5, accent)

    def test_sticker_link_feeds_labels(self):
        from .models import Item
        self.client.force_login(self.admin)
        self.save(sticker_base="https://example.com/i")
        item = Item.create_asset(name="Kettle")
        from .views import label_base
        from django.test import RequestFactory
        self.assertEqual(label_base(RequestFactory().get("/")), "https://example.com/i")
        self.assertContains(self.save(sticker_base="javascript:alert(1)"), "The sticker link must be a web address")


TOKEN = secrets.token_urlsafe(32)


@override_settings(INVENTORY_DESKTOP=True, INVENTORY_DESKTOP_TOKEN=TOKEN)
class DesktopEnter(TestCase):
    def test_launch_token_signs_in_the_owner_without_a_password(self):
        self.assertEqual(self.client.get("/_desktop/enter/?t=wrong").status_code, 404)
        self.assertRedirects(self.client.get("/inventory/"), "/login/?next=/inventory/")
        response = self.client.get(f"/_desktop/enter/?t={TOKEN}")
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        page = self.client.get("/inventory/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'action="/logout/"')
        self.assertNotContains(page, 'href="/people/"')
        self.assertContains(page, 'href="/settings/branding/"')
        owner = get_user_model().objects.get()
        self.assertTrue(owner.is_superuser)
        self.assertFalse(owner.has_usable_password())

    def test_sign_in_page_points_back_to_the_app(self):
        self.assertContains(self.client.get("/login/"), "Open the app to continue")

    @override_settings(INVENTORY_DESKTOP=False)
    def test_handoff_is_off_on_the_nas(self):
        self.assertEqual(self.client.get(f"/_desktop/enter/?t={TOKEN}").status_code, 404)
