from django.db import models, transaction
from django.utils import timezone
from django.core.exceptions import ValidationError

class Location(models.Model):
    # A canonical path expresses the hierarchy; parents are created on entry.
    path = models.CharField(max_length=240, unique=True)
    def __str__(self):
        return self.path

class Collection(models.Model):
    name = models.CharField(max_length=100, unique=True)
    def __str__(self):
        return self.name

class Document(models.Model):
    KINDS = [(x,x) for x in ("Invoice","Manual","Warranty","Service report","Photo","Other")]
    digest = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=32, choices=KINDS)
    pages = models.JSONField(default=list)
    state = models.CharField(max_length=16, default="queued",db_index=True)
    lease = models.DateTimeField(null=True)
    token = models.CharField(max_length=40,blank=True)
    text = models.TextField(blank=True)
    suggestions = models.JSONField(default=dict)
    warnings = models.JSONField(default=list)
    preview = models.CharField(max_length=500,blank=True)
    created = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        return self.name

class Purchase(models.Model):
    invoice = models.OneToOneField(Document,on_delete=models.PROTECT,related_name="purchase")
    retailer = models.CharField(max_length=180, blank=True)
    reference = models.CharField(max_length=180, blank=True)
    date = models.DateField(null=True,blank=True)
    total = models.DecimalField(max_digits=12,decimal_places=2,null=True,blank=True)
    currency = models.CharField(max_length=3,default="GBP")
    def __str__(self):
        return self.retailer or self.invoice.name

class PurchaseLine(models.Model):
    purchase = models.ForeignKey(Purchase,on_delete=models.PROTECT,related_name="lines")
    name = models.CharField(max_length=180)
    qty = models.PositiveSmallIntegerField()
    unit_price = models.DecimalField(max_digits=12,decimal_places=2,null=True,blank=True)
    tracked = models.BooleanField(default=True)

class Counter(models.Model):
    last = models.PositiveIntegerField(default=21000000)

class Item(models.Model):
    STATUSES = [(s,s) for s in ("In use","Stored","Lent","Sold","Disposed")]
    code = models.CharField(max_length=8,primary_key=True)
    name = models.CharField(max_length=180)
    category = models.CharField(max_length=100,blank=True)
    manufacturer = models.CharField(max_length=140,blank=True)
    model = models.CharField(max_length=140,blank=True)
    serial = models.CharField(max_length=140,blank=True)
    location = models.ForeignKey(Location,null=True,blank=True,on_delete=models.PROTECT)
    groups = models.ManyToManyField(Collection,blank=True,related_name="items")
    status = models.CharField(max_length=20,choices=STATUSES,default="In use")
    notes = models.TextField(blank=True)
    line = models.ForeignKey(PurchaseLine,null=True,blank=True,on_delete=models.PROTECT,related_name="items")
    warranty_provider = models.CharField(max_length=140,blank=True)
    warranty_start = models.DateField(null=True,blank=True)
    warranty_end = models.DateField(null=True,blank=True)
    warranty_notice = models.PositiveSmallIntegerField(default=30)
    service_due = models.DateField(null=True,blank=True)
    service_interval = models.PositiveSmallIntegerField(null=True,blank=True,help_text="Days between services")
    service_notice = models.PositiveSmallIntegerField(default=14)
    documents = models.ManyToManyField(Document,related_name="items",blank=True)
    CURRENCIES = [(c,c) for c in ("GBP","EUR","USD","CAD","AUD","CHF","JPY","INR")]
    cost = models.DecimalField(max_digits=12,decimal_places=2,null=True,blank=True)
    currency = models.CharField(max_length=3,choices=CURRENCIES,default="GBP")
    updated = models.DateTimeField(auto_now=True)
    archived = models.BooleanField(default=False, db_index=True, help_text="Hidden from the inventory but kept, with its label and history.")
    def __str__(self):
        return self.name
    @property
    def grouped(self):
        return f"{self.code[:4]} {self.code[4:]}"
    @property
    def photo(self):
        """The newest photo is the main one."""
        return max((d for d in self.documents.all() if d.kind=="Photo"),key=lambda d:d.pk,default=None)
    def clean(self):
        if self.warranty_start and self.warranty_end and self.warranty_end<self.warranty_start:
            raise ValidationError("Warranty end must follow its start.")
    @classmethod
    @transaction.atomic
    def create_asset(cls, *, code=None, **values):
        if code is None:
            seq,_=Counter.objects.get_or_create(pk=1)
            while True:
                seq.last+=1
                if seq.last>99999999:
                    raise ValidationError("No more eight-digit IDs are available.")
                code=f"{seq.last:08d}"
                if not cls.objects.filter(pk=code).exists():
                    break
            seq.save()
        return cls.objects.create(code=code,**values)

class Relation(models.Model):
    TYPES=[("installed","Installed in"),("accessory","Accessory for"),("related","Related to")]
    source=models.ForeignKey(Item,on_delete=models.CASCADE,related_name="outgoing")
    target=models.ForeignKey(Item,on_delete=models.CASCADE,related_name="incoming")
    kind=models.CharField(max_length=12,choices=TYPES)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["source","target","kind"],name="distinct_connection")]

class Event(models.Model):
    item=models.ForeignKey(Item,on_delete=models.CASCADE,related_name="events")
    date=models.DateField(default=timezone.localdate)
    kind=models.CharField(max_length=20)
    description=models.TextField()
    cost=models.DecimalField(max_digits=12,decimal_places=2,null=True,blank=True)
    document=models.ForeignKey(Document,null=True,blank=True,on_delete=models.PROTECT)
    class Meta:
        ordering=["-date","-pk"]

class Activity(models.Model):
    """Who changed what. Written automatically; only admins can read it, on the Activity page."""
    at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="activity")
    who = models.CharField(max_length=150)
    action = models.CharField(max_length=60)
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.CharField(max_length=40, blank=True)
    target_label = models.CharField(max_length=255, blank=True)
    target_url = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    class Meta:
        ordering = ["-at", "-pk"]
        verbose_name_plural = "activity"
    def __str__(self):
        return f"{self.who} {self.action} {self.target_label}".strip()

class PairedDevice(models.Model):
    """A phone (or tablet) that stays signed in as one person. It holds a random token in a cookie; only its
    SHA-256 is stored. Removing it on the person's page, signing out on it, or a new password from an admin
    signs it out."""
    user = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="devices")
    name = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True)
    # The phone app's own key for /api/snapshot (its saved copy for when the hub is asleep); hashed too.
    api_key_hash = models.CharField(max_length=64, blank=True, db_index=True)
    created = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(null=True, blank=True)
    revoked = models.DateTimeField(null=True, blank=True, db_index=True)
    class Meta:
        ordering = ["-created", "-pk"]
    def __str__(self):
        return f"{self.name} ({self.user})"

class PairingCode(models.Model):
    """A one-time code (in a QR code, or typed) that signs a new phone in as one person. Lasts 10 minutes."""
    user = models.ForeignKey("auth.User", on_delete=models.CASCADE, related_name="pairing_codes")
    code_hash = models.CharField(max_length=64, unique=True)
    expires = models.DateTimeField()
    used = models.DateTimeField(null=True, blank=True)
    made_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
