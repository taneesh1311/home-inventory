"""The built-in user guide."""
import re

from django.test import SimpleTestCase

from . import help as guide
from .test_hub import HubTestCase


class Rendering(SimpleTestCase):
    def test_markup_in_a_page_is_escaped_and_unsafe_links_dropped(self):
        title, body = guide.render("# T\n\n<script>alert(1)</script> [x](javascript:alert(1)) [y](//evil.example)\n")
        self.assertEqual(title, "T")
        self.assertNotIn("<script>", body)
        self.assertNotIn("javascript:", body)
        self.assertNotIn("evil.example", body)

    def test_links_between_pages_and_formatting(self):
        _, body = guide.render("See [Items](items.md), **bold**, `code` and [site](https://example.com).\n\n- a\n- b\n\n> Note\n")
        self.assertIn('<a href="/help/items/">Items</a>', body)
        self.assertIn("<strong>bold</strong>", body)
        self.assertIn("<code>code</code>", body)
        self.assertIn("<ul><li>a</li><li>b</li></ul>", body)
        self.assertIn('<p class="help-note">Note</p>', body)

    def test_every_page_has_a_title_and_its_links_go_somewhere(self):
        slugs = {slug for slug, _, _ in guide.pages()}
        self.assertGreaterEqual(len(slugs), 12)
        for slug in slugs:
            title, body = guide.page(slug)
            self.assertTrue(title, slug)
            for target in re.findall(r'href="/help/([a-z0-9-]+)/"', body):
                self.assertIn(target, slugs, f"{slug} links to missing page {target}")
        self.assertIsNone(guide.page("../settings"))
        self.assertIsNone(guide.page("missing"))


class Pages(HubTestCase):
    def test_help_is_readable_before_setup_and_sign_in(self):
        self.assertContains(self.client.get("/help/"), "Getting started")
        self.assertContains(self.client.get("/help/away-from-home/"), "Away from home")
        self.assertEqual(self.client.get("/help/nope/").status_code, 404)
