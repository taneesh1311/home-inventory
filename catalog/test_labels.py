import io
import unittest

import zxingcpp
from PIL import Image, ImageFilter

from . import labels
from .labels import render_label


class TopoLabels(unittest.TestCase):
    def test_print_holds_a_short_url_any_camera_can_open(self):
        for asset_id in ("00000000", "01234567", "21000001", "21000002", "99999999"):
            with self.subTest(asset_id=asset_id):
                label = Image.open(io.BytesIO(render_label(asset_id, "https://inventory.example.com")))
                self.assertEqual(label.size, (236, 236))
                self.assertEqual(label.mode, "1")
                self.assertAlmostEqual(label.info["dpi"][0], 300, places=2)
                gray = label.convert("L")
                for proof in (gray, gray.filter(ImageFilter.GaussianBlur(.5))):
                    decoded = zxingcpp.read_barcode(proof)
                    self.assertIsNotNone(decoded)
                    self.assertEqual(decoded.text, f"HTTPS://INVENTORY.EXAMPLE.COM/{asset_id}")

    def test_local_server_address_fits(self):
        label = Image.open(io.BytesIO(render_label("21000001", "http://127.0.0.1:8381")))
        self.assertEqual(zxingcpp.read_barcode(label.convert("L")).text, "HTTP://127.0.0.1:8381/21000001")

    def test_short_public_sticker_link(self):
        label = Image.open(io.BytesIO(render_label("21000001", "https://example.com/i")))
        gray = label.convert("L")
        for proof in (gray, gray.filter(ImageFilter.GaussianBlur(1.2))):
            self.assertEqual(zxingcpp.read_barcode(proof).text, "HTTPS://EXAMPLE.COM/I/21000001")

    def test_each_sticker_gets_its_own_map_and_reads_from_a_distance(self):
        prints = {}
        for asset_id in ("21000001", "21000002", "21000003"):
            label = Image.open(io.BytesIO(render_label(asset_id, "https://example.com/i"))).convert("L")
            prints[asset_id] = label.tobytes()
            far = label.resize((130, 130), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(.9))
            self.assertEqual(zxingcpp.read_barcode(far).text, f"HTTPS://EXAMPLE.COM/I/{asset_id}")
        self.assertEqual(len(set(prints.values())), 3)

    def test_same_id_always_prints_the_same_map(self):
        payload = labels.label_url("21000001", "https://example.com/i")
        first = labels._draw_topo("21000001", payload, 0, labels.TOPO_COVERAGE[0]).tobytes()
        labels._contours.cache_clear()
        self.assertEqual(first, labels._draw_topo("21000001", payload, 0, labels.TOPO_COVERAGE[0]).tobytes())

    def test_rejects_bad_hosts(self):
        for base in ("", "inventory.example", "https://bad host", "https://" + "x" * 60 + ".example"):
            with self.subTest(base=base), self.assertRaises(ValueError):
                render_label("21000001", base)

    def test_caption_and_payload_require_ascii_digits(self):
        for invalid in ("1234567", "123456789", "１２３４５６７８", "1234 5678", 12345678):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                render_label(invalid, "https://inventory.example")

    def test_pdf_is_a_20mm_page_and_plain_qr_opens_the_item(self):
        from pypdf import PdfReader
        page = PdfReader(io.BytesIO(labels.render_label_pdf("21000001", "https://inventory.example"))).pages[0]
        self.assertAlmostEqual(float(page.mediabox.width) * 25.4 / 72, 20, delta=0.1)
        self.assertAlmostEqual(float(page.mediabox.height) * 25.4 / 72, 20, delta=0.1)
        qr = Image.open(io.BytesIO(labels.render_plain_qr("21000001", "https://inventory.example")))
        self.assertEqual([r.text for r in zxingcpp.read_barcodes(qr)], [labels.label_url("21000001", "https://inventory.example")])
