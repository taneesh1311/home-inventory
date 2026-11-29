"""Per-household branding: the house name, app name, logo, accent colour and font.

Stored as branding.json (plus a branding folder of generated icons) in the data folder, so it
travels with the household's data and backups. The defaults are the Yewberry brand, so an install
that never touches the Branding page looks exactly as it always has.

This module must import without Django configured: the Windows setup wizard uses it before the
app starts.
"""
import colorsys
import io
import json
import sys
import os
import re
from pathlib import Path

HEX = re.compile(r"#[0-9a-fA-F]{6}")
DEFAULT_ACCENT = "#5F7350"
DEFAULTS = {
    "house": "Yewberry",
    "app_name": "Yewberry Inventory",
    "accent": DEFAULT_ACCENT,
    "font": "inter",
    "logo": False,
    "sticker_base": "",
}
# Fonts that ship with Windows, each with fallbacks for iPhone, Mac and Android.
FONTS = {
    "inter": ("Clean (Inter / Segoe UI)", 'Inter,"Segoe UI",Arial,sans-serif'),
    "segoe": ("System (Segoe UI / San Francisco)", '"Segoe UI",system-ui,-apple-system,Arial,sans-serif'),
    "rounded": ("Friendly (Candara)", 'Candara,"Segoe UI",ui-rounded,"SF Pro Rounded",sans-serif'),
    "humanist": ("Humanist (Trebuchet)", '"Trebuchet MS","Segoe UI",Helvetica,sans-serif'),
    "geometric": ("Geometric (Bahnschrift)", 'Bahnschrift,"DIN Alternate","Segoe UI",sans-serif'),
    "serif": ("Classic serif (Georgia)", 'Georgia,"Times New Roman",serif'),
    "book": ("Book (Cambria)", 'Cambria,Georgia,"Times New Roman",serif'),
    "mono": ("Typewriter (Consolas)", 'Consolas,ui-monospace,"SF Mono",Menlo,monospace'),
}
PRESETS = [
    ("Sage", "#5F7350"), ("Forest", "#2F6B4F"), ("Ocean", "#2B6CB0"), ("Slate", "#4A5568"),
    ("Plum", "#7B4B94"), ("Rose", "#B4436C"), ("Terracotta", "#B5562E"), ("Ochre", "#A06A12"),
]
ICON_SIZES = (16, 32, 48, 180, 192, 512)
LOGO_MIN = 256           # pixels on the shortest side; smaller logos look soft on phones
LOGO_MAX_BYTES = 8 * 1024 * 1024
FOLDER = "branding"      # overridden by settings.INVENTORY_FOLDERS["branding"] when Django runs


class BrandingError(ValueError):
    pass


def folder_name():
    try:
        from django.conf import settings
        return settings.INVENTORY_FOLDERS["branding"]
    except Exception:
        return os.environ.get("INVENTORY_BRANDING_FOLDER", FOLDER)


def _file(data):
    return Path(data) / "branding.json"


_cache = {}


def load(data):
    """The household's branding merged over the defaults (cached until the file changes)."""
    path = _file(data)
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return dict(DEFAULTS)
    if _cache.get(path, (None,))[0] != stamp:
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            values = clean({**DEFAULTS, **stored})
        except (OSError, ValueError):
            values = dict(DEFAULTS)
        _cache[path] = (stamp, values)
    return dict(_cache[path][1])


def clean(values):
    """Validate and normalise branding values; raises BrandingError for anything unusable."""
    out = dict(DEFAULTS)
    house = " ".join(str(values.get("house", "")).split())[:40]
    if not house:
        raise BrandingError("Enter your house or family name.")
    out["house"] = house
    name = " ".join(str(values.get("app_name", "")).split())[:60]
    out["app_name"] = name or f"{house} Inventory"
    accent = str(values.get("accent", DEFAULT_ACCENT)).strip()
    if not HEX.fullmatch(accent):
        raise BrandingError("Choose a colour like #5F7350.")
    out["accent"] = accent.upper()
    font = str(values.get("font", "inter"))
    out["font"] = font if font in FONTS else "inter"
    out["logo"] = bool(values.get("logo"))
    base = str(values.get("sticker_base", "")).strip().lower().rstrip("/")
    if base and not re.fullmatch(r"https?://[a-z0-9.-]+(:[0-9]{1,5})?(/[a-z0-9]+)*", base):
        raise BrandingError("The sticker link must be a web address like https://example.com/i.")
    out["sticker_base"] = base
    return out


def save(data, values):
    values = clean(values)
    path = _file(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(values, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    _cache.pop(path, None)
    return values


# ---------- Logo ----------

def save_logo(data, source):
    """Check an uploaded logo and write the app's logo and icon sizes from it.

    Accepts PNG, JPEG or WebP (raster only, so an uploaded file can never carry script).
    The logo is centred on a transparent square; a transparent PNG of 512 px or more works best.
    Returns a warning for the owner, or "".
    """
    from PIL import Image, ImageOps, UnidentifiedImageError

    raw = source.read(LOGO_MAX_BYTES + 1) if hasattr(source, "read") else bytes(source)
    if len(raw) > LOGO_MAX_BYTES:
        raise BrandingError("The logo must be under 8 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            kind = probe.format
            if probe.width * probe.height > 40_000_000:
                raise BrandingError("The logo is too large. Use an image under 6000 × 6000 pixels.")
            probe.verify()
        image = Image.open(io.BytesIO(raw))
        image.load()
    except BrandingError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise BrandingError("Choose a PNG, JPEG or WebP image.")
    if kind not in ("PNG", "JPEG", "WEBP"):
        raise BrandingError("Choose a PNG, JPEG or WebP image.")
    image = ImageOps.exif_transpose(image).convert("RGBA")
    box = image.getchannel("A").getbbox()
    if box:
        image = image.crop(box)  # trim transparent margins so the mark fills its space
    if min(image.size) < 64:
        raise BrandingError("The logo is too small. Use at least 256 × 256 pixels.")
    side = max(image.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    target = Path(data) / folder_name()
    target.mkdir(parents=True, exist_ok=True)
    for size in ICON_SIZES:
        icon = square.resize((size, size), Image.LANCZOS)
        if size == 180:  # iOS home-screen icons can't be transparent
            icon = Image.new("RGBA", (size, size), (255, 255, 255, 255))
            icon.alpha_composite(_padded(square, size))
        _write_png(icon, target / f"icon-{size}.png")
    square.resize((48, 48), Image.LANCZOS).save(target / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    _write_png(square.resize((512, 512), Image.LANCZOS), target / "logo.png")  # last: marks success
    if min(image.size) < LOGO_MIN:
        return "The logo is quite small, so it may look soft. 512 × 512 px or larger works best."
    return ""


def _padded(square, size):
    from PIL import Image
    inner = int(size * 0.8)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(square.resize((inner, inner), Image.LANCZOS), ((size - inner) // 2,) * 2)
    return canvas


def _write_png(image, path):
    temporary = path.with_suffix(".tmp")
    image.save(temporary, format="PNG", optimize=True)
    os.replace(temporary, path)


def remove_logo(data):
    target = Path(data) / folder_name()
    for name in ["logo.png", "favicon.ico", *[f"icon-{s}.png" for s in ICON_SIZES]]:
        try:
            (target / name).unlink()
        except FileNotFoundError:
            pass


def logo_version(data):
    try:
        return (Path(data) / folder_name() / "logo.png").stat().st_mtime_ns // 1_000_000
    except OSError:
        return 0


# ---------- Colour ----------

def _rgb(value):
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{round(max(0, min(1, c)) * 255):02X}" for c in rgb)


def _mix(a, b, amount):
    """Blend colour a toward b by amount (0 keeps a)."""
    a, b = _rgb(a), _rgb(b)
    return _hex(tuple(x + (y - x) * amount for x, y in zip(a, b)))


def _luminance(value):
    def channel(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in _rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _toward(value, target, against, ratio):
    """Move value toward target until it reaches the contrast ratio against a background."""
    for step in range(21):
        candidate = _mix(value, target, step / 20)
        if contrast(candidate, against) >= ratio:
            return candidate
    return target


def palette(accent):
    """Light and dark theme variables built around one accent colour."""
    h, l, s = colorsys.rgb_to_hls(*_rgb(accent))
    calm = _hex(colorsys.hls_to_rgb(h, l, min(s, 0.45)))  # a muted version to tint the neutrals
    light_surface = _mix("#FCFCFA", calm, 0.025)
    light_accent = _toward(accent, "#000000", light_surface, 4.6)
    light_tint = _mix(light_surface, accent, 0.16)
    light = {
        "--bg": _mix("#F6F5F1", calm, 0.06), "--surface": light_surface,
        "--border": _mix("#E4E3DC", calm, 0.12), "--hover": _mix("#EFEEE8", calm, 0.08),
        "--ink": _mix("#25282A", calm, 0.25), "--sub": _mix("#444A4D", calm, 0.25),
        "--muted": _mix("#5E6467", calm, 0.2), "--accent": light_accent,
        "--on-accent": "#FFFFFF" if contrast("#FFFFFF", light_accent) >= 4.5 else "#111111",
        "--tint": light_tint,
        "--accent-ink": _toward(_mix(light_accent, "#000000", 0.15), "#000000", light_tint, 5.5),
        "--input-bg": "#FFFFFF", "--th-bg": _mix("#F8F7F3", calm, 0.04),
        "--row-line": _mix("#ECEBE5", calm, 0.08), "--control-border": _mix("#B8B7AE", calm, 0.15),
        "--glow": light_accent + "33",
    }
    dark_bg = _mix("#161819", calm, 0.07)
    dark_surface = _mix("#1F2223", calm, 0.08)
    dark_accent = _toward(_mix(accent, "#FFFFFF", 0.3), "#FFFFFF", dark_surface, 6.0)
    dark = {
        "--bg": dark_bg, "--surface": dark_surface, "--border": _mix("#34383A", calm, 0.12),
        "--hover": _mix("#26292B", calm, 0.1), "--ink": _mix("#EEEEEA", calm, 0.08),
        "--sub": _mix("#D5D6D1", calm, 0.08), "--muted": _mix("#B2B4AF", calm, 0.1),
        "--accent": dark_accent, "--on-accent": dark_bg,
        "--tint": _mix(dark_bg, dark_accent, 0.2), "--accent-ink": _mix(dark_accent, "#FFFFFF", 0.35),
        "--input-bg": _mix("#1A1C1D", calm, 0.07), "--th-bg": _mix("#1C1F20", calm, 0.07),
        "--row-line": _mix("#2C3032", calm, 0.1), "--control-border": _mix("#5B6063", calm, 0.15),
        "--glow": dark_accent + "22",
    }
    return light, dark


def theme_css(brand):
    """Inline CSS that applies the household's colour and font; empty for the Yewberry defaults."""
    rules = []
    if brand["font"] != "inter":
        rules.append(":root{--font:%s}" % FONTS[brand["font"]][1])
    if brand["accent"].upper() != DEFAULT_ACCENT:
        light, dark = palette(brand["accent"])

        def block(values):
            return ";".join(f"{k}:{v}" for k, v in values.items())
        rules.append(":root{%s}" % block(dark))
        rules.append(":root[data-theme=light]{%s}" % block(light))
        rules.append("@media (prefers-color-scheme:light){:root:not([data-theme=dark]){%s}}" % block(light))
    return "".join(rules)


def theme_colours(brand):
    """(light background, dark background) for the browser's theme-color tags."""
    if brand["accent"].upper() == DEFAULT_ACCENT:
        return "#F4F2EA", "#171A15"
    light, dark = palette(brand["accent"])
    return light["--bg"], dark["--bg"]


# ---------- Django ----------

def context(request):
    from django.conf import settings
    from django.utils.safestring import mark_safe

    brand = load(settings.DATA)
    light_bg, dark_bg = theme_colours(brand)
    version = logo_version(settings.DATA) if brand["logo"] else 0
    return {
        "brand": {
            **brand,
            # Built only from validated hex colours and the fixed font stacks above.
            "css": mark_safe(theme_css(brand)),
            "version": version,
            "light_bg": light_bg,
            "dark_bg": dark_bg,
        },
        "desktop": settings.INVENTORY_DESKTOP,
        "folder_app": "Finder" if sys.platform == "darwin" else "File Explorer",
        # In the Windows app: is this the app's own window, and may phones connect?
        "loopback": request.META.get("REMOTE_ADDR", "") in ("127.0.0.1", "::1"),
        "lan": settings.INVENTORY_DESKTOP and _lan(settings.DATA),
    }


def _lan(data):
    try:
        hub = json.loads((Path(data) / "hub.json").read_text(encoding="utf-8"))
        return bool(hub.get("lan") or (hub.get("cloud") or {}).get("on"))
    except (OSError, ValueError):
        return False
