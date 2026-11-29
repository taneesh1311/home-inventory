"""A brand-new hub (Docker, NAS, VM) has no accounts. Like Home Assistant's onboarding, every page
leads to /onboarding/ until the owner account exists. The Windows app sets up its owner itself."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import redirect

OPEN = ("/onboarding/", "/help/", "/static/", "/api/", "/brand/", "/manifest.webmanifest", "/sw.js", "/_desktop/")
_ready = False


def needs_onboarding():
    global _ready
    if _ready or settings.INVENTORY_DESKTOP:
        return False
    _ready = get_user_model().objects.exists()
    return not _ready


class OnboardingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(OPEN) and needs_onboarding():
            return redirect("/onboarding/")
        return self.get_response(request)


def reset():
    """Tests start with an empty database."""
    global _ready
    _ready = False
