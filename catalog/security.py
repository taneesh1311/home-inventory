import ipaddress

from django.conf import settings
from django.http import HttpResponseBadRequest


def local_host(host):
    """True for names a home network uses: IP addresses, localhost, *.local, single-word names."""
    name = host.lower()
    if name.startswith("["):  # [::1]:8381
        name = name[1:name.find("]")]
    elif name.count(":") == 1:
        name = name.rsplit(":", 1)[0]
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    name = name.rstrip(".")
    return bool(name) and (name == "localhost" or name.endswith(".local") or "." not in name
                           or name in getattr(settings, "INVENTORY_EXTRA_HOSTS", ()))


class LocalHosts:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.META.get("inventory.remote"):  # arrived through the Away-from-home tunnel
            from inventory_hub import cloud
            expected = cloud.hostname()
            host = (request.META.get("HTTP_HOST") or "").lower().split(":")[0].rstrip(".")
            if not expected or host != expected:
                return HttpResponseBadRequest("Unknown host name.")
            response = self.get_response(request)
            # First middleware, so this sees every cookie (sessions are added further in). Over HTTPS
            # they're marked Secure; plain-HTTP home-network cookies stay usable.
            for cookie in response.cookies.values():
                cookie["secure"] = True
            return response
        if getattr(settings, "INVENTORY_LOCAL_HOSTS", False):
            host = request.META.get("HTTP_HOST") or request.META.get("SERVER_NAME", "")
            if not local_host(host):
                return HttpResponseBadRequest("Unknown host name.")
        return self.get_response(request)


class PrivateResponses:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["Cache-Control"] = "private, no-store"
        response["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        return response
