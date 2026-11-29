"""The sticker's caption: the item ID under the code, large enough to read off a 20 mm thermal sticker.

The digits are Consolas Bold outlines (label_glyphs.json, the face the item page uses for IDs), so the
sticker carries the letter shapes as vector paths and looks the same on any computer, including the server.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

ID_SIZE = 32        # font size in print dots: digits about 1.7 mm tall
ID_TRACKING = 1.0   # a little air between digits so they stay apart on a thermal head
ID_GAP = 11         # code to the top of the digits


@lru_cache(maxsize=1)
def _font():
    return json.loads((Path(__file__).with_name("label_glyphs.json")).read_text(encoding="utf-8"))["mono"]


_NUMBER = re.compile(r"-?[0-9.]+")


@lru_cache(maxsize=1)
def _digit_top():
    """Height of the digits above the baseline, in font units."""
    font = _font()
    return max(float(v) for d in "0123456789" for v in _NUMBER.findall(font["glyphs"][d][1])[1::2])


def _advance(char, size):
    return _font()["glyphs"][char][0] * size / _font()["upm"]


def layout(asset_id, art_side, size):
    """Code on top, the grouped ID centred under it, the pair centred on the size x size sticker.

    Returns (art_left, art_top, glyphs) with glyphs as (char, x, baseline, font size)."""
    text = asset_id[:4] + " " + asset_id[4:]
    cap = _digit_top() * ID_SIZE / _font()["upm"]
    top = round((size - (art_side + ID_GAP + cap)) / 2)
    baseline = top + art_side + ID_GAP + cap
    width = sum(_advance(c, ID_SIZE) + ID_TRACKING for c in text) - ID_TRACKING
    x = (size - width) / 2
    glyphs = []
    for char in text:
        if char != " ":
            glyphs.append((char, x, baseline, ID_SIZE))
        x += _advance(char, ID_SIZE) + ID_TRACKING
    return round((size - art_side) / 2), top, glyphs


def _num(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


def svg_paths(glyphs):
    """One <path> per digit, in sticker pixels (font outlines are y-up, hence the negative y scale)."""
    out = []
    for char, x, baseline, size in glyphs:
        k = size / _font()["upm"]
        out.append(f'<path transform="matrix({_num(k)} 0 0 {_num(-k)} {_num(x)} {_num(baseline)})" d="{_font()["glyphs"][char][1]}"/>')
    return out


_TOKEN = re.compile(r"[MLQZ]|-?[0-9.]+")


def _contours(d, k, x0, y0, scale, steps=8):
    """Flatten one glyph's outline into polygons in raster pixels."""
    tokens = _TOKEN.findall(d)
    contours, pts, i = [], [], 0

    def pt(a, b):
        return ((x0 + float(a) * k) * scale, (y0 - float(b) * k) * scale)
    while i < len(tokens):
        op = tokens[i]
        i += 1
        if op == "M":
            pts = [pt(tokens[i], tokens[i + 1])]
            i += 2
        elif op == "L":
            pts.append(pt(tokens[i], tokens[i + 1]))
            i += 2
        elif op == "Q":
            (cx, cy), (ex, ey) = pt(tokens[i], tokens[i + 1]), pt(tokens[i + 2], tokens[i + 3])
            i += 4
            sx, sy = pts[-1]
            for n in range(1, steps + 1):
                t = n / steps
                pts.append(((1 - t) ** 2 * sx + 2 * (1 - t) * t * cx + t * t * ex,
                            (1 - t) ** 2 * sy + 2 * (1 - t) * t * cy + t * t * ey))
        elif op == "Z":
            if len(pts) > 2:
                contours.append(pts)
            pts = []
    return contours


def _area(poly):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) / 2


def raster(pen, glyphs, scale):
    """Fill the digits on a high-resolution greyscale layer: outer shapes black, counters (holes) white."""
    for char, x, baseline, size in glyphs:
        k = size / _font()["upm"]
        polys = _contours(_font()["glyphs"][char][1], k, x, baseline, scale)
        if not polys:
            continue
        outer = _area(max(polys, key=lambda p: abs(_area(p)))) > 0
        for poly in sorted(polys, key=lambda p: (_area(p) > 0) != outer):
            pen.polygon(poly, fill=0 if (_area(poly) > 0) == outer else 255)
