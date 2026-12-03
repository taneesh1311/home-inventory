import os
import secrets
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
# Create the folder before resolving: Windows only expands short (8.3) names such as RUNNER~1 for
# folders that exist, and every "is this file inside the data folder" check compares resolved paths.
DATA = Path(os.getenv("INVENTORY_DATA", BASE_DIR / "data"))
DATA.mkdir(exist_ok=True, parents=True)
DATA = DATA.resolve()
HTTPS = os.getenv("INVENTORY_HTTPS") == "1"
SECRET_KEY = os.getenv("INVENTORY_SECRET_KEY")
if not SECRET_KEY:
    if HTTPS:
        raise ImproperlyConfigured("Configure INVENTORY_SECRET_KEY for deployment.")
    local = DATA / ".local-key"
    if not local.exists():
        try:
            with local.open("x") as handle:
                handle.write(secrets.token_urlsafe(64))
        except FileExistsError:
            pass
    SECRET_KEY = local.read_text()
DEBUG = False
# Windows desktop app: one household on one PC, served only to this computer (see desktop/launcher.py).
INVENTORY_DESKTOP = os.getenv("INVENTORY_DESKTOP") == "1"
INVENTORY_DESKTOP_TOKEN = os.getenv("INVENTORY_DESKTOP_TOKEN", "")
if INVENTORY_DESKTOP and len(INVENTORY_DESKTOP_TOKEN) < 32:
    raise ImproperlyConfigured("The desktop app needs a launch token.")
# Folder names inside the data folder. The NAS keeps its original names; the desktop app uses
# friendlier ones because people can see the folder in File Explorer.
INVENTORY_FOLDERS = ({"originals": "Documents", "previews": "Thumbnails", "branding": "Branding"}
                     if INVENTORY_DESKTOP else
                     {"originals": "originals", "previews": "previews", "branding": "branding"})
# The desktop app keeps nightly backups in a Backups folder next to the data.
INVENTORY_BACKUPS = Path(os.environ["INVENTORY_BACKUPS"]).resolve() if os.getenv("INVENTORY_BACKUPS") else None
ALLOWED_HOSTS = [h.strip() for h in os.getenv("INVENTORY_HOSTS","localhost,127.0.0.1,[::1]").split(",") if h.strip()]
# "local" (the hub's default) accepts any address a home network uses: IP addresses, localhost,
# <name>.local and single-word names like "nas". A web page can't use DNS rebinding to reach the hub,
# because that needs a dotted public domain name, which "local" refuses. Other names are listed alongside.
INVENTORY_LOCAL_HOSTS = "local" in ALLOWED_HOSTS
if INVENTORY_LOCAL_HOSTS:
    INVENTORY_EXTRA_HOSTS = [h.lower() for h in ALLOWED_HOSTS if h != "local"]
    ALLOWED_HOSTS = ["*"]  # checked by catalog.security.LocalHosts instead
ROOT_URLCONF = "config.urls"
INSTALLED_APPS = ["django.contrib.auth","django.contrib.contenttypes","django.contrib.sessions","django.contrib.messages","django.contrib.staticfiles","catalog"]
MIDDLEWARE = ["catalog.security.LocalHosts","django.middleware.security.SecurityMiddleware","whitenoise.middleware.WhiteNoiseMiddleware","django.contrib.sessions.middleware.SessionMiddleware","django.middleware.common.CommonMiddleware","django.middleware.csrf.CsrfViewMiddleware","django.contrib.auth.middleware.AuthenticationMiddleware","catalog.pairing.DeviceSignIn","catalog.audit.AuditMiddleware","catalog.onboarding.OnboardingMiddleware","django.contrib.messages.middleware.MessageMiddleware","django.middleware.clickjacking.XFrameOptionsMiddleware","catalog.security.PrivateResponses"]
TEMPLATES = [{"BACKEND":"django.template.backends.django.DjangoTemplates","APP_DIRS":True,"OPTIONS":{"context_processors":["django.template.context_processors.request","django.contrib.auth.context_processors.auth","django.contrib.messages.context_processors.messages","catalog.branding.context","inventory_hub.updates.context"]}}]
DATABASES = {"default":{"ENGINE":"django.db.backends.sqlite3","NAME":DATA/"inventory.sqlite3","OPTIONS":{"timeout":30,"transaction_mode":"IMMEDIATE"}}}
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
WHITENOISE_USE_FINDERS = not HTTPS
TIME_ZONE = "Europe/London"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = HTTPS
if HTTPS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO","https")
    SECURE_SSL_REDIRECT = True
elif os.getenv("INVENTORY_TRUST_PROXY") == "1":
    # The NAS serves plain HTTP on the LAN and HTTPS through the Caddy proxy side by side.
    # Trust the proxy's scheme header so HTTPS requests pass Django's CSRF origin checks.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO","https")
SECURE_REFERRER_POLICY = "same-origin"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME":"django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME":"django.contrib.auth.password_validation.MinimumLengthValidator","OPTIONS":{"min_length":12}},
    {"NAME":"django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME":"django.contrib.auth.password_validation.NumericPasswordValidator"},
]
FILE_UPLOAD_MAX_MEMORY_SIZE = 1024*1024
DATA_UPLOAD_MAX_NUMBER_FILES = 25

SESSION_COOKIE_AGE = 365 * 24 * 60 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
INVENTORY_LABEL_HOST = os.getenv("INVENTORY_LABEL_HOST", "").strip().lower()
# Permanent public link printed on stickers, e.g. https://example.com/i. It must keep working
# for the life of the stickers; a Worker there forwards /i/<id> to the private app.
INVENTORY_STICKER_BASE = os.getenv("INVENTORY_STICKER_BASE", "").strip().lower().rstrip("/")
