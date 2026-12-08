"""Read-only desktop update notices from the project's public GitHub releases."""
import http.client
import json
import re
import urllib.request
from typing import NamedTuple

from . import VERSION

RELEASES = "https://github.com/taneesh1311/home-inventory/releases"
LATEST_API = "https://api.github.com/repos/taneesh1311/home-inventory/releases/latest"


class Release(NamedTuple):
    version: str
    url: str


available = None


def version_parts(value):
    match = re.fullmatch(r"v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})", value or "")
    return tuple(map(int, match.groups())) if match else None


def check(current=VERSION):
    """Return a newer stable release, or None. Let the caller distinguish a failed request."""
    request = urllib.request.Request(LATEST_API, headers={
        "User-Agent": f"HomeInventoryDesktop/{current}",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(request, timeout=5) as response:
        data = json.loads(response.read(2_000_000))
    tag = data.get("tag_name") if isinstance(data, dict) else None
    latest = version_parts(tag) if isinstance(tag, str) else None
    installed = version_parts(current)
    if latest and installed and latest > installed and not (data.get("draft") or data.get("prerelease")):
        return Release(".".join(map(str, latest)), f"{RELEASES}/tag/{tag}")
    return None


def run(stopping):
    global available
    while not stopping.is_set():
        try:
            available = check()
        except (OSError, ValueError, http.client.HTTPException):
            pass  # Keep the last known result when GitHub is unavailable.
        stopping.wait(24 * 60 * 60)


def context(request):
    from django.conf import settings
    user = getattr(request, "user", None)
    if (available and settings.INVENTORY_DESKTOP and user and user.is_authenticated and (user.is_staff or user.is_superuser)
            and not request.META.get("inventory.remote") and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")):
        return {"desktop_update": available}
    return {}
