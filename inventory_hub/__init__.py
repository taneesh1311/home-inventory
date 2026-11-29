"""The Home Inventory hub: one server that runs everywhere, like Home Assistant Core.

The same hub runs inside the Windows app (desktop/launcher.py), in the Docker image (NAS, Raspberry Pi,
VM, any Linux box: `python -m inventory_hub`) and from source. It serves the web app, reads uploaded
documents, makes nightly backups and announces itself on the home network so the phone app can find it.
"""
VERSION = "1.1.0"
SERVICE_TYPE = "_home-inventory._tcp.local."
DEFAULT_PORT = 8381
