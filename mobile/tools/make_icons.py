"""Make every app icon from the one YourInventory mark (blue tile, white box outline).

Run from the repository root:  .venv-desktop/bin/python mobile/tools/make_icons.py mobile
Writes the iOS AppIcon (1024 px), Android launcher icons and www/icon.png. Needs Pillow."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw
M = Path(sys.argv[1])  # mobile/
BIG = 4096
TOP, BOTTOM = (0x6C, 0xC4, 0xFF), (0x3F, 0x8C, 0xF0)

def gradient(n):
    g = Image.new("RGB", (n, n))
    px = g.load()
    for y in range(n):
        for x in range(n):
            t = (x + y) / (2 * (n - 1))
            px[x, y] = tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM))
    return g

def cube(n, box, width):
    """White cube outline (48-unit artwork) scaled into box=(x0,y0,size) on an n x n RGBA layer."""
    layer = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, size = box
    s = size / 48
    P = lambda x, y: (x0 + x * s, y0 + y * s)
    w = round(width * s)
    lines = [[(24, 10), (37, 17.5), (37, 30.5), (24, 38), (11, 30.5), (11, 17.5), (24, 10)],
             [(11, 17.5), (24, 25), (37, 17.5)], [(24, 25), (24, 38)]]
    for line in lines:
        pts = [P(*p) for p in line]
        d.line(pts, fill="white", width=w, joint="curve")
        for p in pts:
            d.ellipse([p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2], fill="white")
    return layer

small = gradient(256).resize((BIG, BIG), Image.BICUBIC)
full = small.convert("RGBA")
full.alpha_composite(cube(BIG, (0, 0, BIG), 3))
full.convert("RGB").resize((1024, 1024), Image.LANCZOS).save(M / "ios/App/App/Assets.xcassets/AppIcon.appiconset/AppIcon-512@2x.png")

def tile(n, radius_frac, circle=False):
    """Rounded tile (or circle) on transparent, the mark filling it."""
    mask = Image.new("L", (BIG, BIG), 0)
    md = ImageDraw.Draw(mask)
    if circle: md.ellipse([0, 0, BIG - 1, BIG - 1], fill=255)
    else: md.rounded_rectangle([0, 0, BIG - 1, BIG - 1], radius=int(BIG * radius_frac), fill=255)
    img = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    img.paste(full, (0, 0), mask)
    return img.resize((n, n), Image.LANCZOS)

# Web app screen (www/icon.png, 192 px) and Android legacy icons
tile(192, 0.22).save(M / "www/icon.png")
res = M / "android/app/src/main/res"
for d, n in {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}.items():
    tile(n, 0.22).save(res / f"mipmap-{d}/ic_launcher.png")
    tile(n, 0, circle=True).save(res / f"mipmap-{d}/ic_launcher_round.png")
    fg = cube(BIG, (BIG * 17 / 108, BIG * 17 / 108, BIG * 74 / 108), 3)  # artwork square over the 72dp visible area
    fg.resize((n * 9 // 4, n * 9 // 4), Image.LANCZOS).save(res / f"mipmap-{d}/ic_launcher_foreground.png")
print("ok")
