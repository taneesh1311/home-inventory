"""The activity log: records who created, changed or deleted things while signed in to the site.

Changes made without a signed-in request (the document worker, backups, management commands) are not logged.
Passwords are never recorded.
"""
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal
from ipaddress import ip_address, ip_network

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.urls import reverse

_request = ContextVar("audit_request", default=None)

# Bookkeeping fields that change on their own and would only add noise.
SKIP = {"updated", "lease", "token", "state", "text", "suggestions", "warnings", "preview", "pages", "digest", "created"}
# Models whose changes are logged, and what to call them.
NAMES = {"Collection": "group", "Item": "item", "Document": "document", "Relation": "link",
         "Event": "service entry", "Purchase": "purchase", "PurchaseLine": "purchase line", "User": ""}


class AuditMiddleware:
    """Makes the current request available to the signal handlers below."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request.set(request)
        try:
            return self.get_response(request)
        finally:
            _request.reset(token)


# Only the HTTPS proxy (Caddy, on the containers' private network) may say who the real client is.
# Anyone else could put any address in X-Forwarded-For, so for them the connection's own address is used.
PROXY_NETWORKS = [ip_network(n) for n in ("127.0.0.0/8", "::1/128", "172.16.0.0/12")]


def client_ip(request):
    try:
        remote = ip_address(request.META.get("REMOTE_ADDR", ""))
    except ValueError:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded and any(remote in net for net in PROXY_NETWORKS):
        try:
            return str(ip_address(forwarded.split(",")[-1].strip()))  # the hop the proxy itself added
        except ValueError:
            pass
    return str(remote)


def display_name(user):
    return (user.get_full_name() or user.username) if user else ""


def describe(obj):
    name = type(obj).__name__
    if name == "Relation":
        return f"{obj.source.name} and {obj.target.name} ({obj.get_kind_display().lower()})"
    if name == "Event":
        return f"{obj.item.name}: {obj.kind}"
    if name == "User":
        return display_name(obj)
    return str(obj)


def link_for(obj):
    routes = {"Item": ("item", "pk"), "Document": ("doc", "pk"), "Relation": ("item", "source_id"),
              "Event": ("item", "item_id"), "User": ("person", "pk")}
    route = routes.get(type(obj).__name__)
    return reverse(route[0], args=[getattr(obj, route[1])]) if route else ""


def record(request, action, *, target=None, target_type="", label="", url=None, changes=None, user=None):
    from .models import Activity
    if user is None and request is not None and request.user.is_authenticated:
        user = request.user
    if target is not None:
        target_type = target_type or NAMES.get(type(target).__name__, type(target).__name__.lower())
        label = label or describe(target)
        url = link_for(target) if url is None else url
    Activity.objects.create(
        user=user, who=display_name(user) or "Unknown", action=action[:60],
        target_type=target_type[:40], target_id=str(getattr(target, "pk", "") or "")[:40],
        target_label=label[:255], target_url=(url or "")[:255], changes=changes or {},
        ip=client_ip(request) if request is not None else None)


def _value(obj, field):
    if field.is_relation:
        return "" if getattr(obj, field.attname) is None else str(getattr(obj, field.name))
    value = getattr(obj, field.attname)
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (date, datetime, Decimal)):
        return str(value)
    text = str(value)
    return text if len(text) <= 500 else text[:497] + "..."


def _snapshot(obj):
    fields = [f for f in obj._meta.concrete_fields if f.name not in SKIP and not (f.primary_key and f.name == "id")]
    return {f.verbose_name[:1].upper() + f.verbose_name[1:]: _value(obj, f) for f in fields}


def _active_request():
    request = _request.get()
    user = getattr(request, "user", None)
    return request if user is not None and user.is_authenticated else None


def _tracked(sender):
    return sender._meta.app_label == "catalog" and sender.__name__ in NAMES


def before_save(sender, instance, raw=False, **kwargs):
    if raw or not _tracked(sender) or instance._state.adding or not _active_request():
        return
    old = sender.objects.filter(pk=instance.pk).first()
    instance._audit_before = _snapshot(old) if old else None


def after_save(sender, instance, created, raw=False, **kwargs):
    if raw or not _tracked(sender):
        return
    request = _active_request()
    if not request:
        return
    after = _snapshot(instance)
    before = getattr(instance, "_audit_before", None)
    if created or before is None:
        record(request, "Created", target=instance, changes={k: ["", v] for k, v in after.items() if v not in ("", "No")})
        return
    changes = {k: [before.get(k, ""), v] for k, v in after.items() if before.get(k, "") != v}
    if changes:
        record(request, "Changed", target=instance, changes=changes)


def after_delete(sender, instance, **kwargs):
    if not _tracked(sender):
        return
    request = _active_request()
    if request:
        gone = type(instance).__name__ in ("Item", "Document", "Collection")
        record(request, "Deleted", target=instance, url="" if gone else None)


def m2m(sender, instance, action, reverse, model, pk_set, **kwargs):
    if action not in ("post_add", "post_remove") or not pk_set:
        return
    request = _active_request()
    if not request:
        return
    from .models import Item
    kind = {Item.groups.through: "group", Item.documents.through: "document"}.get(sender)
    if not kind:
        return
    verb = "Added" if action == "post_add" else "Removed"
    field = "Groups" if kind == "group" else "Documents"

    def change(names):
        return {field: ["", names] if verb == "Added" else [names, ""]}
    if not reverse:  # item.groups.add(...) or item.documents.add(...)
        names = sorted(str(o) for o in model.objects.filter(pk__in=pk_set))
        record(request, f"{verb} {kind}{'s' if len(names) > 1 else ''}", target=instance, changes=change(", ".join(names)))
    else:  # group.items.add(...) or document.items.add(...)
        for item in model.objects.filter(pk__in=pk_set):
            record(request, f"{verb} {kind}", target=item, changes=change(str(instance)))


def logged_in(sender, request, user, **kwargs):
    record(request, "Signed in", user=user)


def logged_out(sender, request, user, **kwargs):
    if user is not None:
        record(request, "Signed out", user=user)


def login_failed(sender, credentials, request=None, **kwargs):
    from .models import Activity
    Activity.objects.create(who=str(credentials.get("username", ""))[:100] or "Unknown", action="Sign-in failed",
                            ip=client_ip(request) if request is not None else None)


def connect():
    pre_save.connect(before_save, dispatch_uid="audit_pre_save")
    post_save.connect(after_save, dispatch_uid="audit_post_save")
    post_delete.connect(after_delete, dispatch_uid="audit_post_delete")
    m2m_changed.connect(m2m, dispatch_uid="audit_m2m")
    user_logged_in.connect(logged_in, dispatch_uid="audit_logged_in")
    user_logged_out.connect(logged_out, dispatch_uid="audit_logged_out")
    user_login_failed.connect(login_failed, dispatch_uid="audit_login_failed")
