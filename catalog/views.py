import json
from django.utils.safestring import mark_safe
import os
import re
from datetime import timedelta
from functools import wraps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib.auth import get_user_model, login
from django.utils.crypto import constant_time_compare
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core import signing
from urllib.parse import urlencode
from django.db import transaction
from django.db.models import Count, OuterRef, Prefetch, Q, Subquery, Sum
from django.db.models.expressions import RawSQL
from django.http import FileResponse,Http404,HttpResponse,HttpResponseBadRequest
from django.shortcuts import render,redirect,get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.clickjacking import xframe_options_sameorigin
from .models import Item,Document,Location,Collection,Event,Relation
from .forms import ItemForm,ServiceForm,RelationForm,UploadForm,SignInForm,PersonForm,NewPasswordForm
from .intake import store_uploads,IntakeError
from . import audit, branding
from .labels import render_label, render_label_pdf, render_label_svg, render_plain_qr, label_art

def in_phone_app(request):
    """The YourInventory phone app adds HomeInventoryApp to its browser's user agent."""
    return "HomeInventoryApp" in request.headers.get("User-Agent", "")


def in_our_app(request):
    """The phone app, or the desktop app joined to a hub elsewhere (YourInventoryDesktop): both stay signed in."""
    agent = request.headers.get("User-Agent", "")
    return "HomeInventoryApp" in agent or "YourInventoryDesktop" in agent


class OwnerLogin(LoginView):
    form_class = SignInForm

    def form_valid(self, form):
        from . import pairing
        response = super().form_valid(form)
        if in_our_app(self.request):
            # Signing in inside the phone or desktop app pairs that device, so it stays signed in.
            device = pairing.pair(self.request, response, form.get_user())
            audit.record(self.request, "Paired a device", target_type="device", label=device.name)
            if in_phone_app(self.request):
                handover = pairing.hand_to_app(self.request, device, self.request.build_absolute_uri(response.url))
                for morsel in response.cookies.values():  # keep the session and device cookies
                    handover.cookies[morsel.key] = morsel
                return handover
            return response
        self.request.session.set_expiry(None if self.request.is_secure() and self.request.POST.get("remember") else 0)
        return response


class SignOut(LogoutView):
    """Sign out. On a paired phone this also unpairs it, so it doesn't sign itself back in."""

    def post(self, request, *args, **kwargs):
        from . import pairing
        device = pairing.device_for(request)
        response = super().post(request, *args, **kwargs)
        pairing.forget(request, response)
        if device:
            audit.record(None, "Signed out on a phone", user=device.user, target_type="device", label=device.name)
        return response


def pair_phone(request):
    """/pair/?code=K7F3-Q9X2&device=Taneesh%27s%20iPhone: the phone app opens this after scanning a pairing
    QR code. A good code signs this phone in as its person for good; it can only be used once."""
    from . import pairing
    code = request.GET.get("code") or request.POST.get("code") or ""
    user = pairing.redeem(code)
    if user is None:
        response = render(request, "catalog/login.html", {
            "form": SignInForm(request), "title": "Sign in", "next": "/",
            "pair_error": "That pairing code has expired or was already used. Make a new one on the Phones and devices page, or sign in below."})
        response.status_code = 400
        return response
    response = redirect("home")
    device = pairing.pair(request, response, user, request.GET.get("device") or request.POST.get("device") or "")
    audit.record(request, "Paired a phone", target_type="device", label=device.name)
    if in_phone_app(request):
        handover = pairing.hand_to_app(request, device, request.build_absolute_uri("/"))
        for morsel in response.cookies.values():
            handover.cookies[morsel.key] = morsel
        return handover
    return response


@login_required
def app_key(request):
    """The phone app opens /pair/key/ when it has no key for this hub's saved copy yet (a phone paired
    before saved copies existed). A paired phone gets one; anything else just goes home."""
    from . import pairing
    device = pairing.device_for(request)
    if not in_phone_app(request) or device is None or device.user != request.user:
        return redirect("home")
    return pairing.hand_to_app(request, device, request.build_absolute_uri("/"))


APP_ORIGINS = ("capacitor://localhost", "https://localhost", "http://localhost", "ionic://localhost")


def snapshot(request):
    """The phone app's saved copy: every item as plain data, for when the hub is asleep or out of reach.
    Read with the app's own key (Authorization: Bearer), which only paired phones have."""
    from . import pairing
    from inventory_hub.server import read_hub
    origin = request.headers.get("Origin", "")
    cors = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Authorization",
            "Access-Control-Allow-Methods": "GET", "Vary": "Origin"} if origin in APP_ORIGINS else {}
    if request.method == "OPTIONS":
        response = HttpResponse(status=204)
    else:
        device = pairing.device_for_key(request)
        if device is None:
            response = HttpResponse(json.dumps({"error": "Pair this phone again."}), status=401,
                                    content_type="application/json")
        else:
            brand = branding.load(settings.DATA)
            items = (Item.objects.filter(archived=False).select_related("location").prefetch_related("groups")
                     .order_by("name"))
            response = HttpResponse(json.dumps({
                "id": read_hub(settings.DATA)["id"], "name": brand["app_name"], "house": brand["house"],
                "accent": brand["accent"], "generated": timezone.now().isoformat(), "for": device.user.get_full_name() or device.user.username,
                "items": [{
                    "code": it.code, "name": it.name, "location": it.location.path if it.location else "",
                    "groups": [g.name for g in it.groups.all()], "status": it.status, "category": it.category,
                    "manufacturer": it.manufacturer, "model": it.model, "serial": it.serial, "notes": it.notes,
                    "warranty_end": it.warranty_end.isoformat() if it.warranty_end else "",
                    "service_due": it.service_due.isoformat() if it.service_due else "",
                } for it in items],
            }), content_type="application/json")
            response["Cache-Control"] = "no-store"
    for key, value in cors.items():
        response[key] = value
    return response


def _pairing_qr(request, user):
    """A one-time code for `user`'s phone, and a QR code holding it with this hub's addresses."""
    from . import pairing
    from inventory_hub.server import read_hub
    code, expires = pairing.new_code(user, made_by=request.user)
    addresses = _connect_addresses(request)
    payload = {"hub": addresses[0] if addresses else f"{request.scheme}://{request.get_host()}",
               "id": read_hub(settings.DATA)["id"], "remote": _remote_url(), "pair": code}
    return {"code": code, "expires": expires, "qr": _qr_image(payload), "for": user}


def page(request,template,**data):
    sections = {"today": "Dashboard", "scan": "Scan", "documents": "Documents",
                "upload": "Documents", "doc": "Documents"}
    section = sections.get(template, "Inventory")
    titles = {"upload": "Add document",
              "detail": str(data.get("it", "")), "doc": str(data.get("doc", ""))}
    data.setdefault("title", titles.get(template, section))
    actions = {"today": ("Add invoice", "/documents/new/", "plus"),
               "inventory": ("Add item", "/items/new/", "plus"),
               "documents": ("Add document", "/documents/new/", "plus")}
    action_label, action_url, action_icon = actions.get(template, ("", "", ""))
    return render(request, "catalog/" + template + ".html", {
        "action_label": action_label,
        "action_url": action_url, "action_icon": action_icon, **data,
    })

@login_required
def today(request):
    now=timezone.localdate()
    upcoming=[]
    active = Item.objects.filter(archived=False).exclude(status__in=["Sold","Disposed"])
    for i in active.filter(Q(warranty_end__gte=now) | Q(service_due__isnull=False)):
        for kind,due,lead in [("Warranty",i.warranty_end,i.warranty_notice),("Service",i.service_due,i.service_notice)]:
            if due and due<=now+timedelta(days=lead) and (kind=="Service" or due>=now):
                upcoming.append((due,i,kind))
    valued = Item.objects.filter(archived=False, cost__isnull=False)
    totals = valued.values("currency").annotate(amount=Sum("cost")).order_by("currency")
    # The chart adds amounts together, so it only appears when every value is in one currency.
    by_group = (Collection.objects.filter(items__archived=False, items__cost__isnull=False)
                .annotate(amount=Sum("items__cost")).order_by("-amount", "name")[:8]) if len(totals) == 1 else []
    value_by_group = [[g.name, round(float(g.amount))] for g in by_group if g.amount]
    return page(request,"today",upcoming=sorted(upcoming,key=lambda x:x[0]),
                value_by_group_json=json.dumps(value_by_group) if value_by_group else "",
                value_currency=totals[0]["currency"] if len(totals) == 1 else "",
                recent=Item.objects.filter(archived=False).annotate(insert_order=RawSQL("rowid", [])).order_by("-insert_order")[:6],
                count=Item.objects.filter(archived=False).count(), totals=totals,
                expiring=active.filter(warranty_end__range=(now,now+timedelta(days=30))).count(),
                missing=active.filter(Q(category="") | Q(location=None)).order_by("name")[:6])

@login_required
def inventory(request):
    photos = Item.documents.through.objects.filter(
        item_id=OuterRef("pk"), document__kind="Photo"
    ).order_by("-document_id").values("document_id")
    show_archived = request.GET.get("archived") == "1"
    items = Item.objects.filter(archived=show_archived).select_related("location").annotate(
        photo_id=Subquery(photos[:1])
    )
    q=request.GET.get("q","").strip()
    if request.GET.get("find") and re.fullmatch(r"[0-9]{8}", q.replace(" ", "")):
        code = q.replace(" ", "")
        if Item.objects.filter(pk=code).exists():
            return redirect("item", code=code)
        return redirect(reverse("scan") + "?code=" + code)
    if q:
        items = items.filter(
            Q(name__icontains=q) | Q(location__path__icontains=q) | Q(groups__name__icontains=q)
            | Q(category__icontains=q) | Q(manufacturer__icontains=q) | Q(model__icontains=q)
            | Q(serial__icontains=q) | Q(code__icontains=q.replace(" ", ""))
        ).distinct()
    for key,field in [("category","category"),("status","status"),("group","groups__name")]:
        if val:=request.GET.get(key): items=items.filter(**{field:val})
    if loc:=request.GET.get("location"):
        items=items.filter(Q(location__path=loc)|Q(location__path__startswith=loc+" / "))
    headings = {"Item":"name","Label number":"code","Category":"category","Location":"location__path",
                "Status":"status","Value":"cost"}
    sort = request.GET.get("sort", "name")
    if sort.removeprefix("-") not in headings.values():
        sort = "name"
    columns = []
    for label, field in headings.items():
        params = request.GET.copy()
        params["sort"] = "-" + field if sort == field else field
        direction = "ascending" if sort == field else "descending" if sort == "-" + field else ""
        columns.append({"label":label, "href":"?" + params.urlencode(), "sort":direction,
                        "arrow":{"ascending":"↑","descending":"↓"}.get(direction,"")})
    chips = []
    for key in ("category","location","status"):
        if value := request.GET.get(key):
            params = request.GET.copy()
            del params[key]
            chips.append((value, "?" + params.urlencode()))
    # Only groups that hold something show; the group being looked at stays so it can be deleted.
    current_group = request.GET.get("group", "")
    groups = Collection.objects.annotate(active=Count("items", filter=Q(items__archived=False))).filter(
        Q(active__gt=0) | Q(name=current_group)).order_by("name")
    return page(request, "inventory", items=items.order_by(sort,"code"), groups=groups,
                current_group=current_group, columns=columns,
                sort=sort, chips=chips, q=q, show_archived=show_archived,
                archived_count=Item.objects.filter(archived=True).count(),
                welcome=_welcome(request) if not show_archived and not Item.objects.exists() else None)


def _welcome(request):
    """First steps for a brand-new inventory, shown until the first item is added."""
    from inventory_hub.server import read_hub
    admin = request.user.is_staff or request.user.is_superuser
    hub = read_hub(settings.DATA)
    return {"admin": admin, "desktop": settings.INVENTORY_DESKTOP, "folder": str(settings.DATA),
            "backup_copy": hub.get("backup_copy") or ""}

@login_required
def edit_item(request,code=None):
    obj=get_object_or_404(Item,pk=code) if code else None
    assigned=request.GET.get("assign","")
    if assigned and not re.fullmatch("[0-9]{8}",assigned):return HttpResponseBadRequest("Invalid asset ID")
    old=str(obj.location or "") if obj else ""
    form=ItemForm(request.POST or None,request.FILES or None,instance=obj,label_suffix="",initial={"room":old,"collections":", ".join(obj.groups.values_list("name",flat=True)) if obj else ""})
    form.fields["collections"].widget.attrs["data-groups"] = ",".join(
        Collection.objects.filter(items__isnull=False).distinct().order_by("name").values_list("name", flat=True))
    if obj:
        form.fields["photo_upload"].label = "Add a photo" if not obj.photo else "New photo"
        if obj.photo:
            form.fields["photo_upload"].help_text = "Becomes the main photo. The current one stays under Photos and documents."
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            if assigned and Item.objects.filter(pk=assigned).exists():return redirect("item",code=assigned)
            photo = None
            if upload := form.cleaned_data.get("photo_upload"):
                try:
                    digest, pages = store_uploads([upload], settings.DATA, images_only=True)
                    photo, _ = Document.objects.get_or_create(digest=digest, defaults={
                        "pages": pages, "name": pages[0]["name"], "kind": "Photo",
                    })
                    if photo.kind != "Photo":
                        raise IntakeError("This image is already saved as a document. Choose an item photo.")
                except IntakeError as exc:
                    form.add_error("photo_upload", str(exc))
            if not form.errors:
                item=form.save(commit=False)
                if not obj:
                    item.code=Item.create_asset(code=assigned or None,name=item.name).code
                path=[];item.location=None
                for segment in form.cleaned_data["room"].split("/"):
                    if segment.strip():
                        path.append(segment.strip())
                        item.location,_=Location.objects.get_or_create(path=" / ".join(path))
                item.save()
                item.groups.set([Collection.objects.get_or_create(name=n.strip())[0] for n in form.cleaned_data["collections"].split(",") if n.strip()])
                if obj and str(item.location or "")!=old:
                    Event.objects.create(item=item,kind="Moved",description=f"{old or 'Unassigned'} → {item.location or 'Unassigned'}")
                if photo:
                    item.documents.add(photo)
                drop_empty_groups()
                return redirect("item",code=item.code)
    general = ["name", "room", "category", "serial", "manufacturer", "model", "warranty_end", "cost", "collections", "photo_upload"]
    sections = [("Notes", ["notes"]), ("Maintenance", ["service_due", "service_interval", "service_notice"])]
    tag = obj.code if obj else assigned
    return page(request,"form",title="Edit item" if obj else "Add item",form=form,
                tag_number=f"{tag[:4]} {tag[4:]}" if tag else "",
                qr=label_art(tag or "00000000", label_base(request)),
                general_fields=[form[key] for key in general],
                sections=[(label, [form[key] for key in keys], any(key in form.errors for key in keys))
                          for label, keys in sections],
                locations=Location.objects.order_by("path"),
                cancel_url=reverse("item",args=[code]) if code else reverse("inventory"))

@login_required
def detail(request,code):
    records = Item.objects.select_related("location", "line__purchase__invoice").prefetch_related(
        Prefetch("documents", queryset=Document.objects.only("pk", "name", "kind").order_by("pk")),
        Prefetch("outgoing", queryset=Relation.objects.select_related("target")),
        Prefetch("incoming", queryset=Relation.objects.select_related("source")),
        Prefetch("events", queryset=Event.objects.select_related("document").defer("document__text")),
    )
    item = get_object_or_404(records, pk=code)
    return page(request, "detail", it=item, qr=label_art(item.pk, label_base(request)), studio=studio_link(request, item.pk),
                sc=ServiceForm(initial={"date": timezone.localdate()}), available=Document.objects.exclude(items=item).exclude(kind="Photo").only("pk", "name", "kind").order_by("name"),
                linkable=Item.objects.filter(archived=False).exclude(pk=item.pk).select_related("location").only("code", "name", "location__path").order_by("name"),
                web_search=web_search(item.name, item.manufacturer, item.model))

def web_search(name, manufacturer="", model="", images=False):
    """A web search for the item: make and model when known (they find the exact product), else its name."""
    query = " ".join(p for p in (manufacturer, model) if p) or name
    return "https://www.google.com/search?" + urlencode({"q": query, **({"udm": "2"} if images else {})})

def drop_empty_groups():
    """A group exists only while something is in it (archived items count, so restoring keeps their groups)."""
    Collection.objects.filter(items__isnull=True).delete()

@login_required
@require_POST
def delete_group(request):
    group = get_object_or_404(Collection, name=request.POST.get("group", ""))
    name, count = group.name, group.items.count()
    group.delete()
    messages.success(request, f"Deleted the {name} group." + (f" Its {count} item{'s' if count != 1 else ''} stay in your inventory." if count else ""))
    return redirect("inventory")

@login_required
@require_POST
def action(request,code,op):
    with transaction.atomic():
        it=get_object_or_404(Item,pk=code)
        if op=="link":
            docs=Document.objects.filter(pk__in=[p for p in request.POST.getlist("document") if p.isdecimal()])
            if not docs:return HttpResponseBadRequest("Choose a document to link.")
            it.documents.add(*docs)
        elif op=="unlink":
            it.documents.remove(get_object_or_404(Document,pk=request.POST.get("document")))
        elif op=="relate_many":
            # From this item's page: "contains" puts the chosen items inside it, "installed_in" puts it inside them.
            how=request.POST.get("how")
            others=list(Item.objects.filter(pk__in=request.POST.getlist("item")).exclude(pk=it.pk))
            if how not in ("contains","installed_in","accessory","related") or not others:
                return HttpResponseBadRequest("Choose how they are linked and at least one item.")
            for other in others:
                if how=="contains":source,target,kind=other,it,"installed"
                elif how=="installed_in":source,target,kind=it,other,"installed"
                elif how=="accessory":source,target,kind=other,it,"accessory"
                else:source,target=(other,it) if it.code>other.code else (it,other);kind="related"
                Relation.objects.get_or_create(source=source,target=target,kind=kind)
        elif op=="relation":
            f=RelationForm(request.POST)
            if not f.is_valid():return HttpResponseBadRequest("Select a relationship and an item.")
            other=f.cleaned_data["target"];kind=f.cleaned_data["kind"]
            if it==other:return HttpResponseBadRequest("Choose a different item.")
            source,target=(other,it) if kind=="related" and it.code>other.code else (it,other)
            Relation.objects.get_or_create(source=source,target=target,kind=kind)
        elif op=="unrelate":
            get_object_or_404(Relation.objects.filter(Q(source=it)|Q(target=it)),pk=request.POST.get("relation")).delete()
        elif op in ("archive","restore"):
            it.archived = op=="archive"
            it.save(update_fields=["archived","updated"])
            messages.success(request, "Item archived. It is hidden from the inventory until you restore it." if it.archived else "Item restored.")
        elif op=="delete":
            if not it.archived:return HttpResponseBadRequest("Archive an item before deleting it.")
            name=it.name
            it.delete()
            drop_empty_groups()
            messages.success(request, f"{name} was deleted.")
            return redirect(reverse("inventory")+"?archived=1")
        elif op=="service":
            f=ServiceForm(request.POST)
            if not f.is_valid():
                problems=" ".join(f"{f.fields[k].label if k in f.fields else 'Entry'}: {e}" for k,errors in f.errors.items() for e in errors)
                messages.error(request,"The service entry was not saved. "+problems)
                return redirect("item",code=code)
            ev=f.save(commit=False);ev.kind="Service";ev.item=it;ev.save()
            if ev.document:it.documents.add(ev.document)
            if it.service_interval:it.service_due=ev.date+timedelta(days=it.service_interval)
            else:it.service_due=None
            it.save()
        else:raise Http404
    return redirect("item",code=code)

@login_required
def documents(request):
    q=request.GET.get("q","")
    docs=Document.objects.select_related("purchase").exclude(kind="Photo").filter(Q(name__icontains=q)|Q(text__icontains=q)).order_by("-created")
    return page(request,"documents",docs=docs,q=q,columns=[{"label": label} for label in ("Type","Name","Retailer","Date","Total","State")])

@login_required
def upload(request):
    form=UploadForm(request.POST or None,initial={"kind":request.GET.get("kind","Invoice")})
    if request.method=="POST" and form.is_valid():
        try:
            digest,pages=store_uploads(request.FILES.getlist("files"),settings.DATA)
            doc,created=Document.objects.get_or_create(digest=digest,defaults={"pages":pages,"name":form.cleaned_data["name"] or pages[0]["name"],"kind":form.cleaned_data["kind"]})
            if code:=request.GET.get("item"):get_object_or_404(Item,pk=code).documents.add(doc)
            if not created:messages.info(request,"This original is already in your library.")
            return redirect("doc",pk=doc.pk)
        except IntakeError as exc:form.add_error(None,str(exc))
    return page(request,"upload",form=form)

@login_required
def document(request,pk):
    return page(request,"doc",doc=get_object_or_404(Document,pk=pk))

@login_required
@xframe_options_sameorigin  # the document quick view shows the file inside this app's own page
def file(request,pk,n):
    doc=get_object_or_404(Document,pk=pk)
    if n=="preview":
        if not doc.preview:raise Http404
        path=doc.preview;mime="image/png";name="preview.png"
    else:
        if not n.isdecimal() or int(n)>=len(doc.pages):raise Http404
        entry=doc.pages[int(n)];path=entry["path"];mime=entry["mime"];name=entry["name"]
    real=(settings.DATA/path).resolve()
    if not real.is_relative_to(settings.DATA.resolve()) or not real.is_file():raise Http404
    return FileResponse(real.open("rb"),content_type=mime,filename=name)

@login_required
def scan(request):
    raw=request.GET.get("code","");code=raw.replace(" ","").strip()
    valid=bool(re.fullmatch("[0-9]{8}",code))
    if valid and Item.objects.filter(pk=code).exists():return redirect("item",code=code)
    secure_url="" if request.is_secure() or not settings.INVENTORY_LABEL_HOST else f"https://{settings.INVENTORY_LABEL_HOST}/scan/"
    return page(request,"scan",secure_url=secure_url,unknown=code if valid else "",invalid=bool(raw) and not valid)

def label_base(request):
    """The address printed on stickers: the public sticker link, the private hostname, else this server."""
    if settings.INVENTORY_STICKER_BASE:
        return settings.INVENTORY_STICKER_BASE
    if settings.INVENTORY_LABEL_HOST:
        return "https://" + settings.INVENTORY_LABEL_HOST
    sticker = branding.load(settings.DATA)["sticker_base"]  # set on the Branding page once phones can reach the app
    if sticker:
        return sticker
    return request.scheme + "://" + request.get_host().lower()

def short(request,code):
    """Sticker QR codes hold HOST/<eight digits>; send them to the item, on HTTPS when configured."""
    if settings.INVENTORY_LABEL_HOST and not request.is_secure():
        return redirect(f"https://{settings.INVENTORY_LABEL_HOST}/items/{code}/")
    return redirect("item",code=code)

STUDIO_SALT = "label-studio"
STUDIO_TOKEN_AGE = 12 * 60 * 60  # the token only unlocks this one sticker image, which is printed in plain view anyway


def studio_link(request, code):
    """A label-studio:// link that has the Label Studio desktop app fetch this item's sticker without a login."""
    src = request.build_absolute_uri(reverse("label_svg", args=[code])) + "?" + urlencode({"t": signing.dumps(code, salt=STUDIO_SALT)})
    return "label-studio://import?" + urlencode({"src": src, "name": f"Topo-{code}-20mm.svg"})


def label(request,code,kind="png"):
    try:
        studio = signing.loads(request.GET.get("t", ""), salt=STUDIO_SALT, max_age=STUDIO_TOKEN_AGE) == code
    except signing.BadSignature:
        studio = False
    if not studio and not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    get_object_or_404(Item,pk=code)
    base=label_base(request)
    if kind=="svg":
        response=HttpResponse(render_label_svg(code, base),content_type="image/svg+xml")
    elif kind=="pdf":
        response=HttpResponse(render_label_pdf(code, base),content_type="application/pdf")
    elif kind=="qr":
        response=HttpResponse(render_plain_qr(code, base),content_type="image/png")
    else:
        response=HttpResponse(render_label(code, base),content_type="image/png")
    if not studio:
        name=f"QR-{code}.png" if kind=="qr" else f"Topo-{code}-20mm.{kind}"
        response["Content-Disposition"]=f'attachment; filename="{name}"'
    return response

@login_required
def calendar(request,code,kind):
    it=get_object_or_404(Item,pk=code)
    if kind not in ("service","warranty"):raise Http404
    date=getattr(it,"service_due" if kind=="service" else "warranty_end")
    if not date:raise Http404
    lead=getattr(it,kind+"_notice")
    title=(kind.capitalize()+" · "+it.name).replace("\\","\\\\").replace(";","\\;").replace(",","\\,").replace("\r","").replace("\n","\\n")
    url=request.build_absolute_uri(reverse("item",args=[code]))
    rows=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Yewberry//Inventory//EN","BEGIN:VEVENT",f"UID:{code}-{kind}@yewberry.inventory","DTSTAMP:"+timezone.now().strftime("%Y%m%dT%H%M%SZ"),"DTSTART;VALUE=DATE:"+date.strftime("%Y%m%d"),"SUMMARY:"+title,"URL:"+url,"BEGIN:VALARM",f"TRIGGER:-P{lead}D","ACTION:DISPLAY","DESCRIPTION:Inventory reminder","END:VALARM","END:VEVENT","END:VCALENDAR"]
    res=HttpResponse("\r\n".join(rows)+"\r\n",content_type="text/calendar; charset=utf-8");res["Content-Disposition"]=f'attachment; filename="{code}-{kind}.ics"';return res


# People and the activity log. Only admins see these pages; for everyone else they do not exist.
ROLE_LABELS = {"superadmin": "Super admin", "admin": "Admin", "user": "User"}

def is_admin(user):
    return user.is_authenticated and user.is_active and (user.is_superuser or user.is_staff)

def role_of(user):
    return "superadmin" if user.is_superuser else "admin" if user.is_staff else "user"

def admin_only(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not is_admin(request.user):
            raise Http404
        return view(request, *args, **kwargs)
    return wrapped

def can_manage(actor, target):
    """Admins look after everyone except the super admin, whom only the super admin can change."""
    return actor.is_superuser or not target.is_superuser

def describe_person(person):
    return {"person": person, "role": role_of(person), "role_label": ROLE_LABELS[role_of(person)],
            "has_password": person.has_usable_password(),
            "status": "Signed out for good" if not person.is_active else "No password yet" if not person.has_usable_password() else "Can sign in"}

@admin_only
def people(request):
    from .audit import record
    User = get_user_model()
    form = PersonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        person = User(username=data["username"], first_name=data["name"].strip(), is_staff=data["role"] == "admin")
        if data["password1"]:
            person.set_password(data["password1"])
        else:
            person.set_unusable_password()
        person.save()
        record(request, "Added person", target=person,
               changes={"Username": ["", person.username], "Role": ["", ROLE_LABELS[data["role"]]]})
        messages.success(request, f"Added {person.first_name}." + ("" if data["password1"] else " Set a password before they sign in."))
        return redirect("people")
    everyone = User.objects.order_by("-is_superuser", "-is_staff", "-is_active", "first_name", "username")
    return page(request, "people", title="People", action_label="Activity log", action_url="/activity/", action_icon="clock", rows=[describe_person(p) for p in everyone], form=form,
                adding=request.method == "POST")

@admin_only
def person(request, pk):
    from .audit import record
    target = get_object_or_404(get_user_model(), pk=pk)
    if not can_manage(request.user, target):
        raise Http404
    myself = target == request.user
    role_locked = myself or target.is_superuser
    password_form = NewPasswordForm(user=target)
    pairing_qr = None
    if request.method == "POST":
        op = request.POST.get("op")
        if op == "details":
            name = request.POST.get("name", "").strip()[:150]
            role = request.POST.get("role")
            changes = {}
            if name and name != target.first_name:
                changes["Name"] = [target.first_name, name]
                target.first_name = name
            if not role_locked and role in ("user", "admin") and role != role_of(target):
                changes["Role"] = [ROLE_LABELS[role_of(target)], ROLE_LABELS[role]]
                target.is_staff = role == "admin"
            if changes:
                target.save(update_fields=["first_name", "is_staff"])
                record(request, "Changed person", target=target, changes=changes)
                messages.success(request, f"Saved {target.get_full_name() or target.username}.")
            return redirect("person", pk=target.pk)
        if op == "password":
            password_form = NewPasswordForm(request.POST, user=target)
            if password_form.is_valid():
                target.set_password(password_form.cleaned_data["password1"])
                target.save(update_fields=["password"])
                if myself:
                    from django.contrib.auth import update_session_auth_hash
                    update_session_auth_hash(request, target)
                if not myself:
                    from .pairing import revoke_all
                    revoke_all(target)
                record(request, "Set password", target=target)
                messages.success(request, f"Password set for {target.get_full_name() or target.username}." + ("" if myself else " They are signed out everywhere until they use it."))
                return redirect("person", pk=target.pk)
        if op in ("disable", "enable") and not myself and not target.is_superuser:
            target.is_active = op == "enable"
            target.save(update_fields=["is_active"])
            if not target.is_active:
                from .pairing import revoke_all
                revoke_all(target)
            record(request, "Turned sign-in " + ("on" if target.is_active else "off"), target=target)
            messages.success(request, f"{target.get_full_name() or target.username} can {'now' if target.is_active else 'no longer'} sign in.")
            return redirect("person", pk=target.pk)
        if op == "pair" and target.is_active:
            pairing_qr = _pairing_qr(request, target)
            record(request, "Made a phone pairing code", target=target)
        if op == "unpair":
            from .models import PairedDevice
            device = PairedDevice.objects.filter(user=target, pk=request.POST.get("device"), revoked__isnull=True).first()
            if device:
                device.revoked = timezone.now()
                device.save(update_fields=["revoked"])
                record(request, "Removed a phone", target=target, changes={"Phone": [device.name, ""]})
                messages.success(request, f"{device.name} is signed out.")
            return redirect("person", pk=target.pk)
    from .models import Activity
    return page(request, "person", title=target.get_full_name() or target.username, pairing=pairing_qr, devices=_devices_of(target), action_label="All people", action_url="/people/", action_icon="user", **describe_person(target),
                myself=myself, role_locked=role_locked, password_form=password_form,
                recent=Activity.objects.filter(user=target)[:15])

@admin_only
def activity(request):
    from django.core.paginator import Paginator
    from .models import Activity
    entries = Activity.objects.select_related("user")
    who = request.GET.get("who", "")
    if who == "failed":
        entries = entries.filter(action="Sign-in failed")
    elif who.isdecimal():
        entries = entries.filter(user_id=who)
    if q := request.GET.get("q", "").strip():
        entries = entries.filter(Q(target_label__icontains=q) | Q(action__icontains=q) | Q(who__icontains=q))
    page_obj = Paginator(entries, 100).get_page(request.GET.get("page"))
    return page(request, "activity", title="Activity", action_label="People", action_url="/people/", action_icon="user", page_obj=page_obj, who=who, q=q,
                people=get_user_model().objects.filter(activity__isnull=False).distinct().order_by("first_name", "username"))


# ---------- Branding (house name, logo, colour, font) ----------

BRAND_FILES = {"logo.png": "image/png", "favicon.ico": "image/x-icon",
               **{f"icon-{s}.png": "image/png" for s in branding.ICON_SIZES}}


def brand_file(request, name):
    """The household's logo and icons. Public like any favicon, so the sign-in page and home-screen icon work."""
    if name not in BRAND_FILES or not branding.load(settings.DATA)["logo"]:
        raise Http404
    real = (settings.DATA / branding.folder_name() / name).resolve()
    if not real.is_relative_to(settings.DATA.resolve()) or not real.is_file():
        raise Http404
    response = FileResponse(real.open("rb"), content_type=BRAND_FILES[name])
    response["Cache-Control"] = "public, max-age=31536000, immutable" if request.GET.get("v") else "no-cache"
    return response


def brand_mark(request):
    """The household's mark when no logo is uploaded: the default symbol in their accent colour, as the
    page header shows it. The phone app lists homes with it (a fixed PNG would always be the default green)."""
    accent = branding.palette(branding.load(settings.DATA)["accent"])[0]["--accent"]
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
           f'<rect width="96" height="96" rx="22" fill="{accent}"/>'
           '<g fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round" transform="translate(16 16) scale(.667)">'
           '<path stroke-width="7" d="M32 8H20A12 12 0 0 0 8 20V32 M64 8H76A12 12 0 0 1 88 20V32 M88 64V76A12 12 0 0 1 76 88H64 M32 88H20A12 12 0 0 1 8 76V64"/>'
           '<path stroke-width="10" d="M31 31L48 49L65 31 M48 49V69"/></g></svg>')
    response = HttpResponse(svg, content_type="image/svg+xml")
    response["Cache-Control"] = "public, max-age=31536000, immutable" if request.GET.get("v") else "no-cache"
    return response


def manifest(request):
    """The install manifest, named and iconned for this household."""
    brand = branding.load(settings.DATA)
    light_bg, _ = branding.theme_colours(brand)
    if brand["logo"]:
        version = branding.logo_version(settings.DATA)
        icons = [{"src": f"/brand/icon-{s}.png?v={version}", "sizes": f"{s}x{s}", "type": "image/png", "purpose": "any"}
                 for s in (192, 512)]
    else:
        icons = [{"src": f"/static/catalog/brand/{n}-{s}.png", "sizes": f"{s}x{s}", "type": "image/png", "purpose": p}
                 for n, p in (("app", "any"), ("maskable", "maskable")) for s in (192, 512)]
    data = {"id": "/", "name": brand["app_name"], "short_name": brand["house"][:12], "start_url": "/", "scope": "/",
            "display": "standalone", "background_color": light_bg, "theme_color": branding.palette(brand["accent"])[0]["--accent"]
            if brand["accent"] != branding.DEFAULT_ACCENT else "#166534", "icons": icons,
            "shortcuts": [{"name": "Scan", "url": "/scan/"}, {"name": "Add item", "url": "/items/new/"}],
            "launch_handler": {"client_mode": ["navigate-existing", "auto"]}, "handle_links": "preferred"}
    response = HttpResponse(json.dumps(data), content_type="application/manifest+json")
    response["Cache-Control"] = "no-cache"
    return response


@admin_only
def brand_settings(request):
    current = branding.load(settings.DATA)
    error = ""
    if request.method == "POST":
        if request.POST.get("op") == "open-folder" and settings.INVENTORY_DESKTOP and is_loopback(request):
            from inventory_hub.server import open_folder
            open_folder(settings.DATA)  # only the household's own folder, only from the app window
            return redirect("branding")
        values = {**current, **{k: request.POST.get(k, "") for k in ("house", "app_name", "accent", "font", "sticker_base")}}
        try:
            warning = ""
            logo = request.FILES.get("logo")
            if request.POST.get("remove_logo"):
                values["logo"] = False
            elif logo:
                warning = branding.save_logo(settings.DATA, logo)
                values["logo"] = True
            branding.save(settings.DATA, values)
            if not values["logo"]:
                branding.remove_logo(settings.DATA)
            audit.record(request, "changed branding", target_type="branding", label=values["house"], url="/settings/branding/")
            messages.success(request, warning or "Branding saved.")
            return redirect("branding")
        except branding.BrandingError as problem:
            error = str(problem)
            current = {**values, "logo": current["logo"]}
    return page(request, "branding", title="Branding", values=current, error=error,
                fonts=[(key, label, stack) for key, (label, stack) in branding.FONTS.items()],
                presets=branding.PRESETS, data_folder=str(settings.DATA) if settings.INVENTORY_DESKTOP else "",
                backups_folder=str(settings.INVENTORY_BACKUPS or ""), version=branding.logo_version(settings.DATA))


# ---------- Windows desktop app ----------

def desktop_enter(request):
    """The desktop window opens here with the launch token from desktop/launcher.py and is signed in as the owner."""
    token = request.GET.get("t", "")
    # Only the app window on this computer: the token never works from another device.
    if not settings.INVENTORY_DESKTOP or not is_loopback(request) or not constant_time_compare(token, settings.INVENTORY_DESKTOP_TOKEN):
        raise Http404
    owner = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by("pk").first()
    if owner is None:
        owner = get_user_model().objects.create_superuser("owner", password=None)
    login(request, owner, backend="django.contrib.auth.backends.ModelBackend")
    request.session.set_expiry(None)
    return redirect("home")


# ---------- Hub: onboarding, discovery info, connecting devices ----------

def is_loopback(request):
    return request.META.get("REMOTE_ADDR", "") in ("127.0.0.1", "::1")


def onboarding(request):
    from .forms import OnboardingForm
    from .onboarding import needs_onboarding
    if not needs_onboarding():
        return redirect("home")
    form = OnboardingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():  # IMMEDIATE: two people racing to claim a new hub can't both win
            if get_user_model().objects.exists():
                return redirect("login")
            owner = get_user_model().objects.create_superuser(data["username"], password=data["password1"],
                                                              first_name=data["name"])
        values = branding.load(settings.DATA)
        branding.save(settings.DATA, {**values, "house": data["house"], "app_name": f"{data['house']} Inventory"})
        login(request, owner, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Your inventory is ready. Add your logo and colours on the Branding page.")
        return redirect("home")
    return render(request, "catalog/onboarding.html", {"form": form, "title": "Welcome"})


def hub_info(request):
    """Public facts the phone app needs to find and show a hub before anyone signs in."""
    from inventory_hub import VERSION
    from inventory_hub.server import read_hub
    from .onboarding import needs_onboarding
    brand = branding.load(settings.DATA)
    version = branding.logo_version(settings.DATA) if brand["logo"] else 0
    response = HttpResponse(json.dumps({
        "app": "home-inventory", "version": VERSION, "id": read_hub(settings.DATA)["id"],
        "name": brand["app_name"], "house": brand["house"], "accent": brand["accent"],
        "logo": f"/brand/icon-192.png?v={version}" if version else f"/brand/mark.svg?v={brand['accent'].lstrip('#')}",
        "onboarded": not needs_onboarding(),
        "saved_copy": 1,  # /api/snapshot and /pair/key/ exist (phone app: keep a copy for when the hub is away)
        "remote": _remote_url(),
    }), content_type="application/json")
    return response


@admin_only
def devices(request):
    """Let phones and other computers on the home network use this inventory. In the Windows app this
    turns network access on and off; an always-on hub (NAS, Docker, Mac) is always on the network, so
    the page just shows how to connect, with the QR code for the phone app."""
    from inventory_hub import runtime
    from inventory_hub.server import read_hub
    if not settings.INVENTORY_DESKTOP:
        return _hub_devices(request)
    hub = read_hub(settings.DATA)
    owner = request.user
    form = NewPasswordForm(request.POST or None, user=owner)
    error = ""
    pairing_qr = None
    if request.method == "POST" and request.POST.get("op") == "pair":
        form = NewPasswordForm(user=owner)
        if hub.get("lan"):
            pairing_qr = _pairing_qr(request, owner)
    elif request.method == "POST" and not is_loopback(request):
        error = "Turn phone access on or off from the app on this computer."
    elif request.method == "POST":
        op = request.POST.get("op")
        if op == "on":
            if not owner.has_usable_password() and not form.is_valid():
                error = "Choose a password first. You'll sign in with it on your phone."
            else:
                if not owner.has_usable_password():
                    owner.set_password(form.cleaned_data["password1"])
                    owner.save()
                    login(request, owner, backend="django.contrib.auth.backends.ModelBackend")
                try:
                    runtime.set_lan(True)
                    audit.record(request, "turned on device access", target_type="hub", label="Home network")
                    messages.success(request, "Phones on your Wi-Fi can now connect.")
                    return redirect("devices")
                except OSError as problem:
                    error = f"Could not open the network connection: {problem}"
        elif op == "off":
            runtime.set_lan(False)
            audit.record(request, "turned off device access", target_type="hub", label="Home network")
            messages.success(request, "Only this computer can open the inventory now.")
            return redirect("devices")
    hub = read_hub(settings.DATA)
    addresses = runtime.lan_urls() if hub.get("lan") else []
    qr = _qr_image({"hub": addresses[0], "id": hub["id"], "remote": _remote_url()}) if addresses else ""
    return page(request, "devices", title="Phones and devices", on=bool(hub.get("lan")), addresses=addresses,
                qr=qr, remote=_remote_url(), needs_password=not owner.has_usable_password(), form=form, error=error, username=owner.username,
                pairing=pairing_qr, my_devices=_devices_of(owner))



def _connect_addresses(request):
    """Addresses a phone on this network can use. On an always-on hub, the address this browser is using
    comes first (inside Docker the hub can't see the NAS's own address); then the hub's own."""
    import ipaddress
    from inventory_hub import runtime
    from inventory_hub.server import read_hub
    if settings.INVENTORY_DESKTOP:
        return runtime.lan_urls() if read_hub(settings.DATA).get("lan") else []
    addresses = []
    host = request.get_host().rsplit(":", 1)[0].strip("[]")
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if not local and not request.is_secure():
        addresses.append(f"http://{request.get_host()}")
    return addresses + [url for url in runtime.lan_urls() if url not in addresses]


def _qr_image(payload):
    import base64, io as _io, qrcode
    stream = _io.BytesIO()
    qrcode.make(json.dumps(payload), box_size=6, border=2).save(stream, format="PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()


def _hub_devices(request):
    """Devices page for an always-on hub (NAS, Docker, Mac): always on the network, so it shows how to connect."""
    from inventory_hub.server import read_hub
    hub = read_hub(settings.DATA)
    addresses = _connect_addresses(request)
    qr = _qr_image({"hub": addresses[0], "id": hub["id"], "remote": _remote_url()}) if addresses else ""
    pairing_qr = _pairing_qr(request, request.user) if request.method == "POST" and request.POST.get("op") == "pair" else None
    return page(request, "devices", title="Phones and devices", on=True, always_on=True, addresses=addresses,
                qr=qr, remote=_remote_url(), needs_password=False, form=None, error="", username=request.user.username,
                pairing=pairing_qr, my_devices=_devices_of(request.user))


def _devices_of(user):
    from .models import PairedDevice
    return PairedDevice.objects.filter(user=user, revoked__isnull=True)


# ---------- Help ----------

def help_index(request):
    """The user guide. Open to everyone (no household data), so it also helps before signing in."""
    from . import help as guide
    return render(request, "catalog/help.html", {"title": "Help", "pages": guide.pages(), "section": "Help"})


def help_page(request, slug):
    from . import help as guide
    found = guide.page(slug)
    if not found:
        raise Http404
    title, body = found
    return render(request, "catalog/help.html", {"title": title, "body": mark_safe(body), "slug": slug,
                                                 "pages": guide.pages(), "section": "Help"})



# ---------- Away from home (YourInventory Cloud) ----------

def _remote_url():
    """The hub's HTTPS address when Away from home is on, else ""."""
    from inventory_hub import cloud
    values = cloud.state(settings.DATA)
    return values.get("url", "") if values.get("on") else ""


def _may_change_remote(request):
    if request.META.get("inventory.remote"):
        return "Change Away from home from your home network, not from outside."
    if settings.INVENTORY_DESKTOP and not is_loopback(request):
        return "Change Away from home from the app on the hub computer."
    return ""


@admin_only
def remote_access(request):
    """Link the hub to a YourInventory Cloud account and turn its HTTPS address on or off."""
    from inventory_hub import cloud
    error = ""
    if request.method == "POST":
        error = _may_change_remote(request)
        op = request.POST.get("op")
        label = "Away from home"
        if not error:
            try:
                if op == "connect":
                    email = request.POST.get("email", "").strip()
                    password = request.POST.get("password", "")
                    slug = request.POST.get("slug", "").strip().lower()
                    if not (email and password and slug):
                        raise cloud.CloudError("Enter the email address, password and address name.")
                    values = cloud.connect(settings.DATA, email=email, password=password, slug=slug,
                                           name=branding.load(settings.DATA)["app_name"], create=True)
                    audit.record(request, "turned on away-from-home access", target_type="hub", label=values["hostname"])
                    messages.success(request, f"Your inventory is now at {values['url']}")
                    return redirect("remote_access")
                if op in ("on", "off"):
                    cloud.set_on(settings.DATA, op == "on")
                    audit.record(request, f"turned {op} away-from-home access", target_type="hub", label=label)
                    messages.success(request, "Away from home is on." if op == "on" else
                                     "Away from home is off. Only your home network can reach the inventory.")
                    return redirect("remote_access")
                if op == "forget":
                    cloud.forget(settings.DATA)
                    audit.record(request, "unlinked YourInventory Cloud", target_type="hub", label=label)
                    messages.success(request, "This inventory is no longer linked to a YourInventory Cloud account.")
                    return redirect("remote_access")
            except cloud.CloudError as problem:
                error = str(problem)
    values = cloud.state(settings.DATA)
    from urllib.parse import urlsplit
    return page(request, "remote", title="Away from home", available=bool(cloud.service_url()),
                domain=urlsplit(cloud.service_url()).hostname or "",
                linked=bool(values.get("tunnel_token")), on=bool(values.get("on")), url=values.get("url", ""),
                account=values.get("account", ""), status=cloud.status(), problem=cloud.problem(),
                blocked=_may_change_remote(request), error=error,
                email_value=request.POST.get("email", "") if request.method == "POST" else "",
                slug_value=request.POST.get("slug", "") if request.method == "POST" else "")
