# PyInstaller build for the desktop app. Run desktop\build.ps1 (Windows) or desktop/build-mac.sh (Mac)
# rather than calling this directly.
#   Windows: dist\Home Inventory\Home Inventory.exe   (Inno Setup then makes the Setup.exe)
#   Mac:     dist/Home Inventory.app                    (build-mac.sh then makes the .dmg)
import re
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent
mac = sys.platform == "darwin"
version = re.search(r'VERSION = "([^"]+)"', (root / "inventory_hub" / "__init__.py").read_text()).group(1)

datas = [
    (str(root / "catalog" / "templates"), "catalog/templates"),
    (str(root / "catalog" / "static"), "catalog/static"),
    (str(root / "catalog" / "artwork"), "catalog/artwork"),
    (str(root / "catalog" / "label_glyphs.json"), "catalog"),
    (str(root / "catalog" / "help"), "catalog/help"),
    (str(root / "desktop" / "setup"), "desktop/setup"),
]
datas += collect_data_files("django", excludes=["**/locale/**"])  # forms/templates Django renders itself
datas += collect_data_files("webview")
hidden = (collect_submodules("catalog", filter=lambda name: ".test_" not in name) + collect_submodules("config")
          + collect_submodules("inventory_hub") + collect_submodules("zeroconf") + collect_submodules("django.contrib.auth")
          + collect_submodules("django.contrib.sessions") + collect_submodules("django.contrib.messages")
          + collect_submodules("django.contrib.contenttypes") + collect_submodules("django.contrib.staticfiles")
          + ["whitenoise.middleware", "pypdf", "pypdfium2", "pillow_heif", "zxingcpp", "qrcode", "waitress", "ifaddr"])
if mac:
    hidden += ["webview.platforms.cocoa"]
elif sys.platform == "win32":
    hidden += ["pystray._win32"]
cloud_url = root / "inventory_hub" / "cloud_url.txt"  # Away from home service address, written by CI
if cloud_url.is_file():
    datas.append((str(cloud_url), "inventory_hub"))
tools = root / "desktop" / "tools"  # cloudflared/ (and optionally tesseract/, poppler/), fetched by the build script
if tools.is_dir():
    datas.append((str(tools), "tools"))

tests = ["catalog.test_labels", "catalog.test_people", "catalog.test_redesign", "catalog.test_studio",
         "catalog.test_workflow", "catalog.test_branding", "catalog.test_hub", "catalog.test_cloud",
         "catalog.test_help", "catalog.test_desktop"]
a = Analysis([str(root / "desktop" / "launcher.py")], pathex=[str(root)], datas=datas, hiddenimports=hidden,
             excludes=["gunicorn", "tkinter", "matplotlib", "numpy.tests", "IPython", *tests], noarchive=False)
pyz = PYZ(a.pure)
# On a Mac PyInstaller turns the 1024 px PNG into an .icns.
icon = (root / "catalog" / "static" / "catalog" / "brand" / "app-1024.png") if mac else (root / "desktop" / "assets" / "app.ico")
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Home Inventory", icon=str(icon), console=False,
          **({} if mac else {"version": str(root / "desktop" / "version.txt")}))
coll = COLLECT(exe, a.binaries, a.datas, name="Home Inventory")

if mac:
    app = BUNDLE(
        coll, name="Home Inventory.app", icon=str(icon), bundle_identifier="com.homeinventory.desktop",
        version=version,
        info_plist={
            "CFBundleDisplayName": "Home Inventory",
            "CFBundleShortVersionString": version,
            "CFBundleVersion": version,
            "LSMinimumSystemVersion": "12.0",
            "LSUIElement": True,  # the launcher restores Dock presence when the window opens
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "Copyright © 2026",
            # Phones on the Wi-Fi: serving the app and announcing it (Bonjour) when Devices is on.
            "NSLocalNetworkUsageDescription": "Lets phones on your Wi-Fi find and open your inventory.",
            "NSBonjourServices": ["_home-inventory._tcp"],
            # The Documents folder is the default place for the household's data.
            "NSDocumentsFolderUsageDescription": "Your inventory's database and documents are kept in a folder you choose.",
        },
    )
