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
