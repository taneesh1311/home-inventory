"""Generate the print-size Topo label (Serial Fine as fallback), validating the exact bitmap returned.

The QR holds a short web address such as HTTPS://INVENTORY.EXAMPLE/21000001, so any
phone camera opens the item. It is written in upper case because QR "alphanumeric"
mode stores upper-case letters, digits and :/. far more compactly than bytes, which
keeps the symbol small enough to stay minimal on a 20 mm sticker.
"""
import hashlib
import io
import math
import random
import re
from functools import lru_cache

import qrcode
import zxingcpp
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import sticker_text

SIZE = 236            # 20 mm at 300 dpi
QR_SIDE = 175         # pixels given to the symbol: 7 print dots per module for a version 2 code
QR_TOP = 12
SCALE = 8             # draw at 8x, then reduce to one-bit for the printer
STROKES = (0.8, 0.88, 0.96)   # data stroke as a fraction of a module, thinnest first
BASE = re.compile(r"https?://[a-z0-9.-]+(:[0-9]{1,5})?(/[a-z0-9]+)*")


def label_url(asset_id: str, base: str) -> str:
    """The address printed in the QR, e.g. HTTPS://EXAMPLE.COM/I/21000001.

    The base may carry a short path. The app answers /<id> and /i/<id> itself, and the public
    sticker link (a Cloudflare Worker on example.com) forwards /i/<id> to the private app."""
    return f"{base.rstrip('/')}/{asset_id}".upper()


def _symbol(payload):
    """The smallest symbol at standard (M) error correction, upgraded to Q when Q still fits.

    Fewer modules means bigger dots on a 20 mm sticker, which matters more for reading than
    the extra correction does.
    """
    def fit(level):
        code = qrcode.QRCode(error_correction=level, border=0)
        code.add_data(payload, optimize=0)
        code.make(fit=True)
        return code
    standard = fit(qrcode.constants.ERROR_CORRECT_M)
    stronger = fit(qrcode.constants.ERROR_CORRECT_Q)
    return stronger if stronger.version == standard.version else standard


def label_art(asset_id: str, base: str) -> str:
    """The printed sticker's artwork (the Topo map code, without its caption) as a data: URL for the label preview."""
    import base64
    try:
        art = _art(asset_id, base).convert("L")
    except (ValueError, RuntimeError):
        return ""  # the preview just shows the blank square; downloading the label still reports the problem
    stream = io.BytesIO()
    art.save(stream, format="PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()


def _monochrome(image):
    return image.point(lambda tone: 255 if tone >= 160 else 0).convert("1")


def _draw(asset_id, payload, mask, stroke):
    code = _symbol(payload)
    code.mask_pattern = mask
    code.makeImpl(False, mask)
    grid = code.modules
    count = len(grid)
    pitch = 12 * SCALE
    canvas = Image.new("L", (count * pitch,) * 2, 255)
    pen = ImageDraw.Draw(canvas)
    finders = ((0, 0), (count - 7, 0), (0, count - 7))

    def in_finder(x, y):
        return any(fx <= x < fx + 7 and fy <= y < fy + 7 for fx, fy in finders)

    # Data modules are round dots joined to their right and lower neighbours, which
    # gives the flowing Serial Fine look while staying thick enough to decode.
    width = round(stroke * pitch)
    radius = width / 2
    for y, row in enumerate(grid):
        for x, dark in enumerate(row):
            if not dark or in_finder(x, y):
                continue
            cx, cy = (x + .5) * pitch, (y + .5) * pitch
            if x + 1 < count and row[x + 1] and not in_finder(x + 1, y):
                pen.line((cx, cy, cx + pitch, cy), fill=0, width=width)
            if y + 1 < count and grid[y + 1][x] and not in_finder(x, y + 1):
                pen.line((cx, cy, cx, cy + pitch), fill=0, width=width)
            pen.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=0)

    # Finder patterns: a rounded ring with a rounded centre.
    for fx, fy in finders:
        left, top = fx * pitch, fy * pitch
        pen.rounded_rectangle((left, top, left + 7 * pitch - 1, top + 7 * pitch - 1),
                              radius=2.2 * pitch, fill=0)
        pen.rounded_rectangle((left + pitch, top + pitch, left + 6 * pitch - 1, top + 6 * pitch - 1),
                              radius=1.4 * pitch, fill=255)
        pen.rounded_rectangle((left + 2 * pitch, top + 2 * pitch, left + 5 * pitch - 1, top + 5 * pitch - 1),
                              radius=0.9 * pitch, fill=0)

    side = QR_SIDE - QR_SIDE % count  # a whole number of pixels per module
    label = Image.new("1", (SIZE, SIZE), 1)
    label.paste(_monochrome(canvas.resize((side, side), Image.Resampling.LANCZOS)),
                ((SIZE - side) // 2, QR_TOP + (QR_SIDE - side) // 2))
    return label


def _reads(label, payload, far=False):
    gray = label.convert("L")
    # Require a clean read and one through camera-like softening; artwork labels must also
    # survive being small in the frame, as when scanned from arm's length.
    proofs = [gray, gray.filter(ImageFilter.GaussianBlur(1.2))]
    if far:
        proofs.append(gray.resize((130, 130), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(.9)))
    for proof in proofs:
        decoded = zxingcpp.read_barcode(proof)
        if not decoded or decoded.text != payload:
            return False
    return True


# ---- Topo: every sticker carries its own contour map, with the code hidden in it ----------
#
# Readers only sample the middle of each module. Dark modules are dots that sit on the map like
# survey points, the middle of every light module is kept clear, and the rest of the square is
# a contour map grown from the asset ID, so no two stickers look alike.

TOPO_COVERAGE = (0.12, 0.084, 0.06)   # share of the free area drawn as contour line, boldest first
TOPO_DOT = 0.65                      # dark-module dot, as a fraction of a module
TOPO_HOLE = 4                        # print pixels kept clear in the middle of light modules
TOPO_LINE = 1.4                      # contour line weight in print pixels


def _terrain(asset_id):
    """A small landscape seeded by the ID: three or four hills or hollows and a gentle ridge."""
    rng = random.Random(hashlib.sha256(asset_id.encode()).digest())
    hills = [(rng.uniform(5, 20), rng.uniform(5, 20), rng.uniform(3.5, 7.5),
              rng.uniform(.5, 1.0) * rng.choice((1, 1, -0.6))) for _ in range(rng.randint(3, 4))]
    angle, wave = rng.uniform(0, math.pi), rng.uniform(.25, .45)
    ca, sa = math.cos(angle), math.sin(angle)

    def height(x, y):
        h = sum(a * math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * s * s)) for cx, cy, s, a in hills)
        return h + .07 * math.sin((x * ca + y * sa) * wave)
    return height


def _marks(count):
    """Module boxes (inclusive) for the three finders with their separators, and the alignment marks."""
    finders = [(x - 1, y - 1, x + 7, y + 7) for x, y in ((0, 0), (count - 7, 0), (0, count - 7))]
    centres = qrcode.util.pattern_position((count - 17) // 4)
    aligns = [(cx - 2, cy - 2, cx + 2, cy + 2) for cx in centres for cy in centres
              if not any(fx0 <= cx <= fx1 and fy0 <= cy <= fy1 for fx0, fy0, fx1, fy1 in finders)]
    return finders, aligns


@lru_cache(maxsize=64)
def _contours(asset_id, count, side, coverage):
    """The map for one sticker at print resolution, as a set of dark pixels."""
    m = side // count
    height = _terrain(asset_id)
    finders, aligns = _marks(count)
    reserved = finders + aligns
    e = .5 / m

    def slope(x, y):  # height change per print pixel
        return math.hypot(height(x + e, y) - height(x - e, y), height(x, y + e) - height(x, y - e)) / (2 * e) / m

    # Pick the contour interval so every map carries about the same amount of line.
    mean = sum(slope(i * count / 40, j * count / 40) for i in range(1, 40) for j in range(1, 40)) / 39 ** 2
    step = mean / coverage
    dark = set()
    for py in range(side):
        for px in range(side):
            mx, my = (px + .5) / m, (py + .5) / m
            if any(x0 <= mx < x1 + 1 and y0 <= my < y1 + 1 for x0, y0, x1, y1 in reserved):
                continue
            k = height(mx, my) / step
            if abs(k - round(k)) * step / (slope(mx, my) + 1e-9) < TOPO_LINE / 2:
                dark.add((px, py))
    return frozenset(dark)


def _draw_topo(asset_id, payload, mask, coverage):
    code = _symbol(payload)
    code.mask_pattern = mask
    code.makeImpl(False, mask)
    grid = code.modules
    count = len(grid)
    side = QR_SIDE - QR_SIDE % count
    m = side // count
    finders, aligns = _marks(count)

    def reserved(x, y):
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in finders + aligns)

    # Round shapes at high resolution: survey-marker finders, ringed alignment marks, data dots.
    q = 40
    hi = Image.new("L", (count * q,) * 2, 255)
    pen = ImageDraw.Draw(hi)

    def rings(x, y, size):
        for inset, fill in ((0, 0), (1, 255), (2, 0)):
            pen.ellipse(((x + inset) * q, (y + inset) * q,
                         (x + size - inset) * q - 1, (y + size - inset) * q - 1), fill=fill)
    for x0, y0, _, _ in finders:
        rings(x0 + 1, y0 + 1, 7)
    for x0, y0, _, _ in aligns:
        rings(x0, y0, 5)
    radius = TOPO_DOT * q / 2
    for y, row in enumerate(grid):
        for x, dark in enumerate(row):
            if dark and not reserved(x, y):
                cx, cy = (x + .5) * q, (y + .5) * q
                pen.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=0)
    art = _monochrome(hi.resize((side, side), Image.Resampling.LANCZOS))
    pixels = art.load()

    for px, py in _contours(asset_id, count, side, coverage):
        pixels[px, py] = 0
    low = (m - TOPO_HOLE) // 2
    for y, row in enumerate(grid):
        for x, dark in enumerate(row):
            if not dark and not reserved(x, y):
                for a in range(low, low + TOPO_HOLE):
                    for b in range(low, low + TOPO_HOLE):
                        pixels[x * m + a, y * m + b] = 1

    label = Image.new("1", (SIZE, SIZE), 1)
    label.paste(art, ((SIZE - side) // 2, QR_TOP + (QR_SIDE - side) // 2))
    return label


def _trim(label):
    left = (SIZE - QR_SIDE) // 2
    art = label.crop((left, QR_TOP, left + QR_SIDE, QR_TOP + QR_SIDE))
    return art.crop(ImageOps.invert(art.convert("L")).getbbox())


@lru_cache(maxsize=256)
def _art(asset_id: str, base: str):
    """The Topo code artwork (one-bit, trimmed to its edges), proven to scan before it is used."""
    if not isinstance(asset_id, str) or not re.fullmatch(r"[0-9]{8}", asset_id):
        raise ValueError("A label needs exactly eight ASCII digits.")
    if not isinstance(base, str) or not BASE.fullmatch(base.lower()):
        raise ValueError("Set INVENTORY_STICKER_BASE or INVENTORY_LABEL_HOST to a web address.")
    payload = label_url(asset_id, base)
    if _symbol(payload).version > 3:
        raise ValueError("The hostname is too long for a 20 mm label.")
    # The Topo map first, then a lighter map if needed, then the plain Serial Fine style.
    for coverage in TOPO_COVERAGE:
        for mask in range(8):
            label = _draw_topo(asset_id, payload, mask, coverage)
            if _reads(label, payload, far=True):
                return _trim(label)
    for stroke in STROKES:
        for mask in range(8):
            label = _draw(asset_id, payload, mask, stroke)
            if _reads(label, payload):
                return _trim(label)
    raise RuntimeError("Could not verify this label before printing.")


@lru_cache(maxsize=256)
def _sticker(asset_id: str, base: str):
    """The finished sticker: the code with the item ID in large digits under it, checked to scan as printed."""
    art = _art(asset_id, base)
    left, top, glyphs = sticker_text.layout(asset_id, art.width, SIZE)
    layer = Image.new("L", (SIZE * SCALE, SIZE * SCALE), 255)
    sticker_text.raster(ImageDraw.Draw(layer), glyphs, SCALE)
    label = layer.resize((SIZE, SIZE), Image.Resampling.BOX).point(lambda tone: 255 if tone >= 128 else 0).convert("1")
    label.paste(art, (left, top))
    if not _reads(label, label_url(asset_id, base)):
        raise RuntimeError("Could not verify this label before printing.")
    return label, art, left, top, glyphs


@lru_cache(maxsize=256)
def render_label(asset_id: str, base: str) -> bytes:
    """The 20 mm sticker as a one-bit 300 dpi PNG: the code with the item ID under it."""
    stream = io.BytesIO()
    _sticker(asset_id, base)[0].save(stream, format="PNG", dpi=(300, 300))
    return stream.getvalue()


@lru_cache(maxsize=256)
def render_label_svg(asset_id: str, base: str) -> str:
    """The same sticker as a 20 x 20 mm SVG for Label Studio: the code as exact printer dots, digits as paths."""
    _, art, left, top, glyphs = _sticker(asset_id, base)
    pixels = art.load()
    runs = []
    for y in range(art.height):
        x = 0
        while x < art.width:
            if pixels[x, y]:
                x += 1
                continue
            start = x
            while x < art.width and not pixels[x, y]:
                x += 1
            runs.append(f"M{left + start} {top + y}h{x - start}v1h-{x - start}z")
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" viewBox="0 0 {SIZE} {SIZE}">',
        f'<rect width="{SIZE}" height="{SIZE}" fill="#fff"/>',
        f'<path fill="#000" shape-rendering="crispEdges" d="{"".join(runs)}"/>',
        '<g fill="#000">', *sticker_text.svg_paths(glyphs), "</g>",
        "</svg>", ""])


@lru_cache(maxsize=256)
def render_label_pdf(asset_id: str, base: str) -> bytes:
    """The same sticker on a 20 x 20 mm PDF page, for printers that are not the label printer."""
    stream = io.BytesIO()
    _sticker(asset_id, base)[0].convert("L").save(stream, format="PDF", resolution=300)
    return stream.getvalue()


@lru_cache(maxsize=256)
def render_plain_qr(asset_id: str, base: str) -> bytes:
    """A plain black-and-white QR code for the same link, with the standard quiet zone, for use anywhere."""
    code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=16, border=4)
    code.add_data(label_url(asset_id, base), optimize=0)
    code.make(fit=True)
    stream = io.BytesIO()
    code.make_image(fill_color="black", back_color="white").get_image().convert("1").save(stream, format="PNG")
    return stream.getvalue()
