# PyInstaller build for the Windows app. Run desktop\build.ps1 rather than calling this directly.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent
datas = [
    (str(root / "catalog" / "templates"), "catalog/templates"),
    (str(root / "catalog" / "static"), "catalog/static"),
    (str(root / "catalog" / "artwork"), "catalog/artwork"),
    (str(root / "catalog" / "label_glyphs.json"), "catalog"),
    (str(root / "desktop" / "setup"), "desktop/setup"),
]
datas += collect_data_files("django", excludes=["**/locale/**"])  # forms/templates Django renders itself
datas += collect_data_files("webview")
hidden = (collect_submodules("catalog", filter=lambda name: ".test_" not in name) + collect_submodules("config") + collect_submodules("inventory_hub") + collect_submodules("zeroconf") + collect_submodules("django.contrib.auth")
          + collect_submodules("django.contrib.sessions") + collect_submodules("django.contrib.messages")
          + collect_submodules("django.contrib.contenttypes") + collect_submodules("django.contrib.staticfiles")
          + ["whitenoise.middleware", "pypdf", "pypdfium2", "pillow_heif", "zxingcpp", "qrcode", "waitress", "ifaddr"])
tools = root / "desktop" / "tools"  # optional: tesseract\ and poppler\ copied in by build.ps1 -WithOcr
if tools.is_dir():
    datas.append((str(tools), "tools"))

a = Analysis([str(root / "desktop" / "launcher.py")], pathex=[str(root)], datas=datas, hiddenimports=hidden,
             excludes=["gunicorn", "tkinter", "catalog.test_labels", "catalog.test_people", "catalog.test_redesign", "catalog.test_studio", "catalog.test_workflow", "catalog.test_branding", "catalog.test_hub", "matplotlib", "numpy.tests", "IPython"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Home Inventory", icon=str(root / "desktop" / "assets" / "app.ico"),
          console=False, version=str(root / "desktop" / "version.txt"))
coll = COLLECT(exe, a.binaries, a.datas, name="Home Inventory")
