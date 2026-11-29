"""Fill an empty database with random, realistic demo data for UI testing.

Run it against a separate data folder, never the live one:

    $env:INVENTORY_DATA = "data/ui-demo"
    python manage.py migrate
    python manage.py seed_demo

It refuses to run if the database already has items. The demo sign-in is written to
<INVENTORY_DATA>/DEMO-LOGIN.txt.
"""
import io
import random
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from PIL import Image, ImageDraw

from catalog.intake import store_uploads
from catalog.models import Collection, Document, Event, Item, Location, Purchase, PurchaseLine, Relation

ROOMS = ["Kitchen", "Kitchen / Under sink", "Living room", "Living room / TV unit", "Office", "Office / Desk drawer",
         "Garage", "Garage / Tool wall", "Garage / Shelf 2", "Loft", "Loft / Christmas box", "Bedroom", "Bathroom",
         "Utility room", "Garden shed"]
CATALOGUE = [
    # name, category, group, maker, price range
    ("Washing machine", "Laundry", "Appliances", "Bosch", (380, 650)),
    ("Tumble dryer", "Laundry", "Appliances", "Beko", (250, 480)),
    ("Dishwasher", "Kitchen", "Appliances", "Miele", (420, 900)),
    ("Fridge freezer", "Kitchen", "Appliances", "Samsung", (500, 1200)),
    ("Kettle", "Kitchen", "Appliances", "Smeg", (40, 150)),
    ("Toaster", "Kitchen", "Appliances", "Dualit", (35, 180)),
    ("Coffee machine", "Kitchen", "Appliances", "Sage", (180, 650)),
    ("Microwave", "Kitchen", "Appliances", "Panasonic", (90, 260)),
    ("Air fryer", "Kitchen", "Appliances", "Ninja", (80, 220)),
    ("Television", "Audio and video", "Electronics", "LG", (450, 1800)),
    ("Soundbar", "Audio and video", "Electronics", "Sonos", (250, 900)),
    ("Games console", "Audio and video", "Electronics", "Sony", (390, 480)),
    ("Laptop", "Computers", "Electronics", "Apple", (900, 2400)),
    ("Monitor", "Computers", "Electronics", "Dell", (180, 650)),
    ("Printer", "Computers", "Electronics", "Brother", (90, 320)),
    ("Wi-Fi access point", "Networking", "Electronics", "Ubiquiti", (120, 220)),
    ("NAS", "Networking", "Electronics", "QNAP", (300, 700)),
    ("Robot vacuum", "Cleaning", "Appliances", "Roborock", (250, 900)),
    ("Cordless vacuum", "Cleaning", "Appliances", "Dyson", (250, 600)),
    ("Cordless drill", "Power tools", "Tools", "Makita", (90, 260)),
    ("Impact driver", "Power tools", "Tools", "DeWalt", (110, 240)),
    ("Mitre saw", "Power tools", "Tools", "Bosch", (180, 520)),
    ("Socket set", "Hand tools", "Tools", "Stanley", (30, 120)),
    ("Ladder", "Access", "Tools", "Werner", (80, 240)),
    ("Pressure washer", "Cleaning", "Garden", "Karcher", (120, 380)),
    ("Lawn mower", "Garden", "Garden", "Hayter", (220, 780)),
    ("Hedge trimmer", "Garden", "Garden", "Stihl", (90, 320)),
    ("Barbecue", "Garden", "Garden", "Weber", (180, 950)),
    ("Patio heater", "Garden", "Garden", "Kingfisher", (70, 240)),
    ("Christmas lights", "Seasonal", "Seasonal", "Lumineo", (20, 90)),
    ("Artificial tree", "Seasonal", "Seasonal", "Habitat", (60, 260)),
    ("Road bike", "Sport", "Sport", "Specialized", (700, 2600)),
    ("Camping tent", "Sport", "Sport", "Vango", (120, 520)),
    ("Electric toothbrush", "Personal care", "Personal", "Oral-B", (40, 220)),
    ("Hair dryer", "Personal care", "Personal", "Dyson", (90, 380)),
    ("Office chair", "Furniture", "Furniture", "Herman Miller", (350, 1300)),
    ("Standing desk", "Furniture", "Furniture", "Flexispot", (250, 700)),
    ("Sofa", "Furniture", "Furniture", "Loaf", (900, 2800)),
    ("Boiler", "Heating", "House", "Worcester Bosch", (1800, 3200)),
    ("Smoke alarm", "Safety", "House", "Nest", (60, 120)),
]
RETAILERS = ["John Lewis", "Currys", "Argos", "Screwfix", "Amazon", "Apple", "B&Q", "Dunelm", "Halfords", "IKEA"]
NOTES = ["", "", "Bought on sale.", "Gift from family.", "Spare filter in the drawer below.",
         "Make sure the water is off before moving it.", "Receipt also emailed.", "Replacement for the old one."]
COLOURS = [(95, 115, 80), (217, 98, 43), (169, 188, 147), (46, 53, 39), (120, 140, 160), (180, 150, 110)]


def picture(text, colour, size=(900, 700)):
    img = Image.new("RGB", size, colour)
    pen = ImageDraw.Draw(img)
    for _ in range(6):
        r = random.randint(60, 260)
        x, y = random.randint(0, size[0]), random.randint(0, size[1])
        shade = tuple(min(255, c + random.randint(20, 60)) for c in colour)
        pen.ellipse((x - r, y - r, x + r, y + r), fill=shade)
    pen.rectangle((40, size[1] - 120, size[0] - 40, size[1] - 40), fill=(250, 250, 245))
    pen.text((60, size[1] - 95), text, fill=(30, 30, 30))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def receipt(retailer, lines, when):
    img = Image.new("RGB", (800, 1100), (252, 252, 248))
    pen = ImageDraw.Draw(img)
    pen.text((60, 60), retailer.upper(), fill=(0, 0, 0))
    pen.text((60, 100), f"Date {when:%d/%m/%Y}", fill=(0, 0, 0))
    y = 180
    for name, price in lines:
        pen.text((60, y), name, fill=(0, 0, 0))
        pen.text((600, y), f"{price:.2f}", fill=(0, 0, 0))
        y += 40
    pen.text((60, y + 40), f"TOTAL GBP {sum(p for _, p in lines):.2f}", fill=(0, 0, 0))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def store(name, data, kind, **fields):
    digest, pages = store_uploads([SimpleUploadedFile(name, data, content_type="image/jpeg")], settings.DATA,
                                  images_only=True)
    return Document.objects.create(digest=digest, pages=pages, name=name, kind=kind, **fields)


class Command(BaseCommand):
    help = "Fill an empty database with random demo data for UI testing."

    def add_arguments(self, parser):
        parser.add_argument("--items", type=int, default=45)
        parser.add_argument("--seed", type=int, default=7)

    def handle(self, *args, items, seed, **options):
        if Item.objects.exists():
            raise CommandError("This database already has items. Point INVENTORY_DATA at an empty demo folder.")
        random.seed(seed)
        today = timezone.localdate()
        users = get_user_model().objects
        password = secrets.token_urlsafe(9)
        user = users.filter(username="demo").first() or users.create_user("demo")
        user.set_password(password)
        user.save()

        rooms = {path: Location.objects.get_or_create(path=path)[0] for path in ROOMS}
        groups = {}
        created = []
        for n in range(items):
            name, category, group, maker, (lo, hi) = CATALOGUE[n % len(CATALOGUE)]
            if n >= len(CATALOGUE):
                name = f"{name} ({random.choice(['spare', 'upstairs', 'old', 'second'])})"
            bought = today - timedelta(days=random.randint(20, 1600))
            has_warranty = random.random() < 0.7
            item = Item.create_asset(
                name=name, category=category, manufacturer=maker,
                model=f"{maker[:2].upper()}-{random.randint(100, 9999)}" if random.random() < 0.8 else "",
                serial=secrets.token_hex(4).upper() if random.random() < 0.6 else "",
                location=rooms[random.choice(ROOMS)] if random.random() < 0.92 else None,
                status=random.choices(["In use", "Stored", "Lent", "Sold"], [80, 12, 5, 3])[0],
                notes=random.choice(NOTES),
                warranty_provider=random.choice([maker, f"{maker} Care", "Retailer"]) if has_warranty else "",
                warranty_start=bought if has_warranty else None,
                warranty_end=bought + timedelta(days=random.choice([365, 730, 1095, 1825])) if has_warranty else None,
                service_due=today + timedelta(days=random.randint(-20, 200)) if random.random() < 0.25 else None,
                service_interval=random.choice([180, 365]) if random.random() < 0.25 else None,
            )
            groups.setdefault(group, Collection.objects.get_or_create(name=group)[0])
            item.groups.add(groups[group])
            if random.random() < 0.2:
                extra = random.choice(["Moving house", "Insured", "Kids"])
                groups.setdefault(extra, Collection.objects.get_or_create(name=extra)[0])
                item.groups.add(groups[extra])
            created.append((item, bought, round(random.uniform(lo, hi), 2)))

        # Invoices: put about three quarters of the items on receipts of one to three lines.
        shuffled = created[:]
        random.shuffle(shuffled)
        priced = shuffled[: int(len(shuffled) * 0.75)]
        while priced:
            size = random.randint(1, 3)
            batch, priced = priced[:size], priced[size:]
            retailer = random.choice(RETAILERS)
            when = min(b for _, b, _ in batch)
            lines = [(item.name, Decimal(str(price))) for item, _, price in batch]
            doc = store(f"{retailer} receipt {when:%Y-%m-%d} {random.randint(10, 99)}.jpg", receipt(retailer, lines, when),
                        "Invoice", state="done", text="\n".join(f"{n} {p}" for n, p in lines))
            purchase = Purchase.objects.create(invoice=doc, retailer=retailer, reference=f"INV-{random.randint(1000, 99999)}",
                                               date=when, total=sum(p for _, p in lines))
            for (item, _, _), (line_name, price) in zip(batch, lines):
                item.line = PurchaseLine.objects.create(purchase=purchase, name=line_name, qty=1, unit_price=price)
                item.save()
                item.documents.add(doc)

        # Item photos for about half the items.
        for item, _, _ in created:
            if random.random() < 0.5:
                item.documents.add(store(f"{item.name} photo {item.code}.jpg", picture(item.name, random.choice(COLOURS)),
                                         "Photo", state="done"))

        # A manual, unreviewed invoices for the inbox, and one document still being read.
        mower = next((i for i, _, _ in created if i.name.startswith("Lawn mower")), created[0][0])
        mower.documents.add(store("Lawn mower manual.jpg", picture("Manual", (230, 230, 220)), "Manual", state="done"))
        for retailer in random.sample(RETAILERS, 3):
            when = today - timedelta(days=random.randint(1, 20))
            lines = [(random.choice(CATALOGUE)[0], Decimal(random.randint(15, 400)))]
            store(f"{retailer} invoice {when:%d %b}.jpg", receipt(retailer, lines, when), "Invoice", state="done",
                  suggestions={"retailer": retailer, "date": when.isoformat(), "total": str(lines[0][1]),
                               "lines": [{"name": n, "qty": 1, "unit_price": str(p)} for n, p in lines]})
        store("Boiler service report.jpg", picture("Service report", (220, 225, 230)), "Service report", state="reading")

        # History and links between items.
        items_only = [i for i, _, _ in created]
        for item in random.sample(items_only, min(12, len(items_only))):
            for _ in range(random.randint(1, 3)):
                Event.objects.create(item=item, kind=random.choice(["Service", "Repair", "Note"]),
                                     description=random.choice(["Filter cleaned", "Annual service", "Replaced battery",
                                                                "Checked and working", "Firmware updated"]),
                                     cost=Decimal(random.choice([0, 0, 25, 60, 120])),
                                     date=today - timedelta(days=random.randint(5, 600)))
        for _ in range(8):
            a, b = random.sample(items_only, 2)
            Relation.objects.get_or_create(source=a, target=b, kind=random.choice(["installed", "accessory", "related"]))

        (settings.DATA / "DEMO-LOGIN.txt").write_text(f"username: demo\npassword: {password}\n")
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {Item.objects.count()} items, {Document.objects.count()} documents. "
            f"Sign-in details: {settings.DATA / 'DEMO-LOGIN.txt'}"))
