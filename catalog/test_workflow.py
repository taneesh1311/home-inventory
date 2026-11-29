import io
import tempfile
from pathlib import Path
from django.test import TestCase,override_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
import zxingcpp
from .models import Collection,Document,Item,Relation
from .management.commands.inventory_worker import process_one
from .intake import suggest_purchase

class InventoryWorkflow(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data=Path(temp.name)
        override=override_settings(DATA=self.data);override.enable();self.addCleanup(override.disable)
        self.client.force_login(get_user_model().objects.create_user("owner"))
    def upload(self):
        pic=io.BytesIO();Image.new("RGB",(40,40),"white").save(pic,"PNG")
        return self.client.post("/documents/new/",{"files":SimpleUploadedFile("receipt.png",pic.getvalue()),"kind":"Invoice","name":"Drive receipt"})
    def test_two_drives_and_duplicate(self):
        self.assertEqual(self.upload().status_code,302);self.upload();self.assertEqual(Document.objects.count(),1)
        process_one();doc=Document.objects.get();self.assertEqual(doc.state,"ready")
        # Invoices are kept as they are: there is no review step that turns them into items.
        self.assertEqual(self.client.get(f"/documents/{doc.pk}/review/").status_code,404)
        self.assertNotContains(self.client.get(f"/documents/{doc.pk}/"),"Review purchase")
        self.assertNotContains(self.client.get("/"),"awaiting review")
        # The file opens in a new tab or in the quick view, which frames it on this site only.
        page=self.client.get(f"/documents/{doc.pk}/")
        self.assertContains(page,'target="_blank" rel="noopener"');self.assertContains(page,"Quick view")
        res=self.client.get(f"/documents/{doc.pk}/files/0/");self.assertEqual(res["X-Frame-Options"],"SAMEORIGIN");res.close()
        i,j=Item.create_asset(name="Drive"),Item.create_asset(name="Drive");self.assertNotEqual(i.code,j.code)
        i.documents.add(doc);j.documents.add(doc)
        self.client.post(f"/items/{i.code}/actions/relation/",{"target":j.code,"kind":"installed"})
        self.assertEqual(Relation.objects.count(),1)
        for p in ["/","/inventory/","/documents/","/scan/",f"/items/{i.code}/",f"/documents/{doc.pk}/",f"/documents/{doc.pk}/files/0/",f"/items/{i.code}/label.png"]:
            res=self.client.get(p);self.assertEqual(res.status_code,200,p);res.close()
        self.assertRedirects(self.client.get("/scan/",{"code":i.grouped}),f"/items/{i.code}/")
        # A sticker scanned by any phone camera opens HOST/<id>, which leads to the item.
        self.assertRedirects(self.client.get(f"/{i.code}"),f"/items/{i.code}/")
        self.assertRedirects(self.client.get(f"/{i.code}/"),f"/items/{i.code}/")
        # With HTTPS configured, plain-HTTP sticker links move to the secure address,
        # and the plain-HTTP scan page offers it (iPhone only allows the live camera there).
        with override_settings(INVENTORY_LABEL_HOST="inventory.example:8444"):
            self.assertRedirects(self.client.get(f"/{i.code}"),f"https://inventory.example:8444/items/{i.code}/",fetch_redirect_response=False)
            self.assertContains(self.client.get("/scan/"),'data-secure-url="https://inventory.example:8444/scan/"')
            self.assertContains(self.client.get("/scan/",secure=True),'data-secure-url=""')
        # The public sticker link path /I/<id> (as the Worker forwards it, or if opened on the app) works too.
        self.assertRedirects(self.client.get(f"/I/{i.code}"),f"/items/{i.code}/")
        self.assertRedirects(self.client.get(f"/i/{i.code}/"),f"/items/{i.code}/")
        with override_settings(INVENTORY_STICKER_BASE="https://example.com/i"):
            res=self.client.get(f"/items/{i.code}/label.png")
            self.assertEqual(zxingcpp.read_barcode(Image.open(io.BytesIO(res.content)).convert("L")).text,f"HTTPS://EXAMPLE.COM/I/{i.code}")
        with override_settings(INVENTORY_LABEL_HOST=""):
            self.assertEqual(self.client.get(f"/items/{i.code}/label.png").status_code,200)
        self.client.logout();self.assertEqual(self.client.get(f"/documents/{doc.pk}/files/0/").status_code,302)
        self.assertRedirects(self.client.get(f"/{i.code}",follow=True),f"/login/?next=/items/{i.code}/")
    def test_assignment_and_service(self):
        fields={"name":"NAS","status":"In use","warranty_notice":30,"service_notice":14,"service_interval":90,"room":"Home / Office","collections":"Desk setup"}
        self.assertEqual(self.client.post("/items/new/?assign=00000031",fields).status_code,302)
        i=Item.objects.get();self.assertEqual(i.pk,"00000031")
        self.client.post(f"/items/{i.pk}/edit/",{**fields,"room":"Home / Study"})
        self.assertTrue(i.events.filter(kind="Moved").exists())
        self.assertEqual(i.groups.get().name,"Desk setup")
        self.assertEqual(self.client.get("/scan/?code=00000032").status_code,200)
        self.assertEqual(Item.objects.count(),1)
    def test_empty_groups_hide_and_groups_can_be_deleted(self):
        kettle=Item.create_asset(name="Kettle");kettle.groups.add(Collection.objects.create(name="Kitchen"))
        Collection.objects.create(name="text")
        names=lambda r:[g.name for g in r.context["groups"]]
        self.assertEqual(names(self.client.get("/inventory/")),["Kitchen"])
        self.assertIn("text",names(self.client.get("/inventory/",{"group":"text"})))  # still reachable to delete
        self.client.post(f"/items/{kettle.pk}/edit/",{"name":"Kettle","collections":"Kitchen","service_notice":14})
        self.assertFalse(Collection.objects.filter(name="text").exists())  # saving tidies empty groups
        self.assertContains(self.client.get("/inventory/",{"group":"Kitchen"}),"Delete the Kitchen group")
        self.assertRedirects(self.client.post("/groups/delete/",{"group":"Kitchen"}),"/inventory/")
        self.assertFalse(Collection.objects.exists());self.assertTrue(Item.objects.filter(pk=kettle.pk).exists())
    def test_archive_hides_restore_brings_back_and_only_archived_items_delete(self):
        item=Item.create_asset(name="Old kettle")
        self.assertContains(self.client.get(f"/items/{item.pk}/"),"Archive item")
        self.assertEqual(self.client.post(f"/items/{item.pk}/actions/delete/").status_code,400)
        self.client.post(f"/items/{item.pk}/actions/archive/")
        item.refresh_from_db();self.assertTrue(item.archived)
        self.assertEqual(list(self.client.get("/inventory/").context["items"]),[])
        self.assertEqual(list(self.client.get("/inventory/",{"archived":"1"}).context["items"]),[item])
        page=self.client.get(f"/items/{item.pk}/")  # the sticker still opens it
        self.assertContains(page,"Restore item");self.assertContains(page,"Delete permanently")
        self.client.post(f"/items/{item.pk}/actions/restore/")
        item.refresh_from_db();self.assertFalse(item.archived)
        self.assertEqual(list(self.client.get("/inventory/").context["items"]),[item])
        self.client.post(f"/items/{item.pk}/actions/archive/")
        self.assertRedirects(self.client.post(f"/items/{item.pk}/actions/delete/"),"/inventory/?archived=1",fetch_redirect_response=False)
        self.assertFalse(Item.objects.filter(pk=item.pk).exists())
    def test_add_photo_and_find_by_room_or_group(self):
        fields = {"name": "Drill", "room": "Garage / Drawer", "collections": "Tools, Small tools",
                  "status": "In use", "warranty_notice": 30, "service_notice": 14}
        new = "/items/new/"
        bad = SimpleUploadedFile("file.pdf", b"%PDF-1.4 EOF %%EOF")
        self.assertContains(self.client.post(new, {**fields, "photo_upload": bad}), "Choose a JPEG")
        self.assertFalse(Item.objects.exists())
        data = io.BytesIO()
        Image.new("RGB", (20, 20)).save(data, "PNG")
        photo = SimpleUploadedFile("drill.png", data.getvalue(), "image/png")
        response = self.client.post(new, {**fields, "photo_upload": photo})
        drill = Item.objects.get()
        self.assertRedirects(response, f"/items/{drill.pk}/")
        self.assertEqual(drill.photo.name, "drill.png")
        data = io.BytesIO()
        Image.new("RGB", (30, 30), "red").save(data, "PNG")
        newer = SimpleUploadedFile("drill-new.png", data.getvalue(), "image/png")
        self.assertContains(self.client.get(f"/items/{drill.pk}/edit/"), 'name="photo_upload"')
        self.assertContains(self.client.get(f"/items/{drill.pk}/"), "https://www.google.com/search?q=Drill")
        self.client.post(f"/items/{drill.pk}/edit/", {**fields, "photo_upload": newer})
        self.assertEqual(Item.objects.get().photo.name, "drill-new.png")
        self.assertEqual(Item.objects.get().documents.filter(kind="Photo").count(), 2)
        drill = Item.objects.get()
        for term in ("garage", "tools", "drawer"):
            inventory = self.client.get("/inventory/", {"q": term})
            self.assertEqual(list(inventory.context["items"]), [drill])
        self.assertContains(self.client.get(new), 'value="Garage / Drawer"')
        # Search filters as you type: no Find button, and a blank search lists everything.
        page = self.client.get("/inventory/").content.decode()
        self.assertNotIn(">Find</button>", page); self.assertIn('id="inventory-results"', page)
        self.assertEqual(list(self.client.get("/inventory/", {"q": ""}).context["items"]), [drill])
        self.assertRedirects(self.client.get("/inventory/", {"q": drill.grouped, "find": "1"}),
                             f"/items/{drill.pk}/")

    def test_invoice_suggestions(self):
        s=suggest_purchase("Parts shop\nInvoice #A17\n23/11/2026\nDrive    2    60.00    120.00\nTotal £120.00")
        self.assertEqual(s["total"],"120.00");self.assertEqual(s["date"],"2026-11-23")
        self.assertEqual(s["lines"][0]["qty"],2)



    def test_cost_is_the_value(self):
        fields={"name":"Kettle","service_notice":14,"cost":"49.99","currency":"EUR"}
        self.client.post("/items/new/",fields)
        kettle=Item.objects.get();self.assertEqual((str(kettle.cost),kettle.currency),("49.99","EUR"))
        self.assertContains(self.client.get("/inventory/"),"EUR 49.99")
        self.assertContains(self.client.get(f"/items/{kettle.pk}/"),"EUR 49.99")
        self.assertContains(self.client.get("/"),"EUR 49.99")
        # Saving without the currency picker keeps the item's currency.
        self.client.post(f"/items/{kettle.pk}/edit/",{"name":"Kettle","service_notice":14,"cost":"52"})
        kettle.refresh_from_db();self.assertEqual((str(kettle.cost),kettle.currency),("52.00","EUR"))

    def test_photos_stay_out_of_the_document_library(self):
        item=Item.create_asset(name="Kettle")
        photo=Document.objects.create(name="kettle-photo.jpg",kind="Photo",digest="p1",pages=[])
        Document.objects.create(name="kettle-manual.pdf",kind="Manual",digest="m1",pages=[])
        Document.objects.create(name="spare-photo.jpg",kind="Photo",digest="p2",pages=[])
        item.documents.add(photo)
        library=self.client.get("/documents/").content.decode()
        self.assertIn("kettle-manual.pdf",library);self.assertNotIn("photo.jpg",library)
        self.assertIn('data-live-results="doc-results"',library);self.assertNotIn(">Search</button>",library)
        self.assertNotIn("kettle-manual.pdf",self.client.get("/documents/",{"q":"zzz"}).content.decode())
        self.assertNotIn('value="Photo"',self.client.get("/documents/new/").content.decode())
        page=self.client.get(f"/items/{item.pk}/").content.decode()
        self.assertNotIn("<strong>spare-photo.jpg</strong>",page);self.assertIn("<strong>kettle-manual.pdf</strong>",page)
        # The main photo is shown in Details, not listed again under Photos and documents.
        self.assertNotIn("kettle-photo.jpg · Photo",page)
        item.documents.add(Document.objects.create(name="kettle-new.jpg",kind="Photo",digest="p3",pages=[]))
        page=self.client.get(f"/items/{item.pk}/").content.decode()
        self.assertIn("kettle-photo.jpg · Photo",page);self.assertNotIn("kettle-new.jpg · Photo",page)
    def test_link_many_documents_and_items(self):
        pc=Item.create_asset(name="Desktop computer")
        parts=[Item.create_asset(name=n) for n in ("Processor","Memory")]
        mouse=Item.create_asset(name="Mouse")
        docs=[Document.objects.create(name=f"d{n}.pdf",kind="Manual",digest=f"d{n}",pages=[]) for n in range(2)]
        url=lambda op:f"/items/{pc.code}/actions/{op}/"
        self.assertEqual(self.client.post(url("link"),{"document":[d.pk for d in docs]}).status_code,302)
        self.assertEqual(pc.documents.count(),2)
        self.assertEqual(self.client.post(url("relate_many"),{"how":"contains"}).status_code,400)
        self.client.post(url("relate_many"),{"how":"contains","item":[p.code for p in parts]+[pc.code]})
        self.client.post(url("relate_many"),{"how":"accessory","item":[mouse.code]})
        self.client.post(url("relate_many"),{"how":"contains","item":[parts[0].code]})
        self.assertEqual(Relation.objects.filter(target=pc,kind="installed").count(),2)
        self.assertTrue(Relation.objects.filter(source=mouse,target=pc,kind="accessory").exists())
        self.assertFalse(Relation.objects.filter(source=pc,target=pc).exists())
        page=self.client.get(f"/items/{pc.code}/").content.decode()
        self.assertIn("<strong>Processor</strong>",page);self.assertIn('id="link-items-sheet"',page)
        self.assertIn("<strong>Desktop computer</strong>",self.client.get(f"/items/{parts[0].code}/").content.decode())
