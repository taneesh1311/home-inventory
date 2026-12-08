"""Phones stay signed in: pairing codes and device tokens.

A person's phone is paired once, either by scanning a one-time QR code (made on the Phones and devices page or
on their page under People) or by signing in with a password inside the YourInventory app. The hub then gives
the phone a random device token in a long-lived cookie. While that cookie is valid the phone is signed in, even
after the app is closed or the hub restarts. Only the token's SHA-256 is stored, so a copy of the database can't
be used to sign in. Signing out on the phone, removing the phone on the person's page, turning off their
sign-in, or an admin setting them a new password ends it.
"""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import login
from django.utils import timezone

COOKIE = "inventory_device"
CODE_MINUTES = 10
TOKEN_DAYS = 400  # renewed on use, so a phone that's used stays paired
SEEN_EVERY = timedelta(hours=1)
# Crockford-style alphabet: no 0/O, 1/I/L, so a code read aloud or typed is unambiguous.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
BACKEND = "django.contrib.auth.backends.ModelBackend"


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def tidy_code(code):
    """'k7f3 q9x2', 'K7F3-Q9X2' -> 'K7F3Q9X2'."""
    return "".join(ch for ch in str(code or "").upper() if ch in ALPHABET)


def new_code(user, made_by=None):
    """A one-time code that pairs a phone as `user`. Returns (code shown as 'XXXX-XXXX', expiry)."""
    from .models import PairingCode
    now = timezone.now()
    PairingCode.objects.filter(expires__lt=now - timedelta(days=1)).delete()
    code = "".join(secrets.choice(ALPHABET) for _ in range(8))
    expires = now + timedelta(minutes=CODE_MINUTES)
    PairingCode.objects.create(user=user, code_hash=_hash(code), expires=expires, made_by=made_by)
    return f"{code[:4]}-{code[4:]}", expires


def redeem(code):
    """The person a valid, unused, unexpired code pairs as (the code is then used up), else None."""
    from .models import PairingCode
    code = tidy_code(code)
    if len(code) != 8:
        return None
    now = timezone.now()
    # A conditional update, so two phones racing with the same code can't both succeed.
    match = PairingCode.objects.filter(code_hash=_hash(code), used__isnull=True, expires__gte=now,
                                       user__is_active=True)
    entry = match.select_related("user").first()
    if not entry or not match.filter(pk=entry.pk).update(used=now):
        return None
    return entry.user


def device_name(request, given=""):
    """'Taneesh's iPhone' style names come from the app; otherwise a guess from the browser."""
    name = " ".join(str(given or "").split())[:80]
    if name:
        return name
    agent = request.headers.get("User-Agent", "")
    if "YourInventoryDesktop" in agent:
        return "Windows computer" if "Windows" in agent else "Mac" if "Macintosh" in agent else "Computer"
    for word in ("iPad", "iPhone", "Android"):
        if word in agent:
            return "Android phone" if word == "Android" else word
    return "Phone or tablet"


def pair(request, response, user, name=""):
    """Sign `user` in on this phone for good: a new device token in a long-lived cookie."""
    from .models import PairedDevice
    token = secrets.token_urlsafe(32)
    device = PairedDevice.objects.create(user=user, name=device_name(request, name), token_hash=_hash(token),
                                         last_seen=timezone.now())
    if not request.user.is_authenticated or request.user != user:
        login(request, user, backend=BACKEND)
    request.session.set_expiry(TOKEN_DAYS * 24 * 3600)
    _set_cookie(response, token)
    return device


def _set_cookie(response, token):
    response.set_cookie(COOKIE, token, max_age=TOKEN_DAYS * 24 * 3600, httponly=True, samesite="Lax",
                        secure=settings.SESSION_COOKIE_SECURE)


def device_for(request):
    """The paired device this request's cookie belongs to, if it's still valid."""
    from .models import PairedDevice
    token = request.COOKIES.get(COOKIE)
    if not token:
        return None
    return (PairedDevice.objects.select_related("user")
            .filter(token_hash=_hash(token), revoked__isnull=True, user__is_active=True).first())


def forget(request, response):
    """Signing out on a paired phone unpairs it."""
    device = device_for(request)
    if device:
        device.revoked = timezone.now()
        device.save(update_fields=["revoked"])
    if COOKIE in request.COOKIES:
        response.delete_cookie(COOKIE, samesite="Lax")


def revoke_all(user):
    from .models import PairedDevice
    return PairedDevice.objects.filter(user=user, revoked__isnull=True).update(revoked=timezone.now())


class DeviceSignIn:
    """After AuthenticationMiddleware: a paired phone whose session has gone (app closed, hub restarted,
    session expired) is signed straight back in as its person."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        device = device_for(request) if COOKIE in request.COOKIES else None
        if device and not request.user.is_authenticated:
            login(request, device.user, backend=BACKEND)
            request.session.set_expiry(TOKEN_DAYS * 24 * 3600)
        response = self.get_response(request)
        if device is not None:
            now = timezone.now()
            if not device.last_seen or now - device.last_seen > SEEN_EVERY:
                type(device).objects.filter(pk=device.pk).update(last_seen=now)
            if COOKIE not in getattr(response, "cookies", {}):
                _set_cookie(response, request.COOKIES[COOKIE])  # keep it from expiring while it's in use
        elif COOKIE in request.COOKIES and COOKIE not in getattr(response, "cookies", {}):
            response.delete_cookie(COOKIE, samesite="Lax")  # removed or expired: stop sending it
        return response


def new_api_key(device):
    """A key the phone app keeps in its own storage, for reading the saved copy (/api/snapshot)."""
    key = secrets.token_urlsafe(32)
    type(device).objects.filter(pk=device.pk).update(api_key_hash=_hash(key))
    return key


def device_for_key(request):
    """The paired device behind an `Authorization: Bearer <key>` header, if it's still valid."""
    from .models import PairedDevice
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer ") or len(header) < 20:
        return None
    return (PairedDevice.objects.select_related("user")
            .filter(api_key_hash=_hash(header[7:].strip()), revoked__isnull=True, user__is_active=True).first())


def hand_to_app(request, device, next_url):
    """After pairing in the phone app: give the app its key, then carry on to `next_url` on this hub.
    The app's start page lives inside the app (capacitor://localhost on iPhone, https://localhost on
    Android), so this is a page that moves there; Django won't redirect to a non-web scheme."""
    import json
    from urllib.parse import urlencode
    from django.http import HttpResponse
    from inventory_hub.server import read_hub
    base = "https://localhost/" if "Android" in request.headers.get("User-Agent", "") else "capacitor://localhost/"
    target = base + "?" + urlencode({"switch": 1, "linked": read_hub(settings.DATA)["id"],
                                     "key": new_api_key(device), "next": next_url})
    page = HttpResponse(
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>Signed in</title><script>location.replace({json.dumps(target)})</script>'
        '<p style="font:16px system-ui;padding:24px">Signed in. Opening your home…</p>')
    page["Cache-Control"] = "no-store"
    return page
