"""Where a household's inventory folder may live, and where its backups are copied.

The live database must sit on this computer's own disk. A synced folder (OneDrive, iCloud Drive, Dropbox,
Google Drive) can clash or roll back the database file, and a network or removable drive stops the inventory
and can damage it when it disconnects. Those places are fine for backup copies, so they're offered there.
"""
import os
import shutil
from pathlib import Path

PRODUCT_FOLDER = "YourInventory"
KEEP_COPIES = 14

SYNCED = (("onedrive", "OneDrive"), ("dropbox", "Dropbox"), ("google drive", "Google Drive"),
          ("googledrive", "Google Drive"), ("icloud", "iCloud Drive"), ("mobile documents", "iCloud Drive"),
          ("library/cloudstorage", "a cloud drive"), ("box sync", "Box"))


def default_folder():
    """C:\\Users\\<name>\\YourInventory or ~/YourInventory: on this computer, outside Documents, which OneDrive
    and iCloud often sync."""
    return Path.home() / PRODUCT_FOLDER


def synced_by(path):
    path = Path(path).expanduser()
    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        root = os.environ.get(variable)
        if root and _inside(path, Path(root)):
            return "OneDrive"
    text = str(path).replace("\\", "/").lower()
    for key, name in SYNCED:
        if key in text:
            return name
    return ""


def drive_kind(path):
    """'network', 'removable' or '' for this computer's own disk."""
    path = Path(path).expanduser()
    text = str(path)
    if text.startswith("\\\\") or text.startswith("//"):
        return "network"
    if os.name == "nt":
        try:
            import ctypes
            kind = ctypes.windll.kernel32.GetDriveTypeW(path.anchor or text[:3])
            return {2: "removable", 4: "network"}.get(kind, "")
        except Exception:
            return ""
    parts = path.parts
    if len(parts) > 2 and parts[1] in ("Volumes", "media", "mnt", "net") and not _is_system_volume(path):
        return "removable"
    return ""


def _is_system_volume(path):
    """On a Mac, /Volumes/Macintosh HD is the start-up disk itself."""
    try:
        return os.stat(Path(*path.parts[:3])).st_dev == os.stat("/").st_dev
    except OSError:
        return False


def _inside(path, root):
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def folder_warning(path):
    """Why `path` is a risky home for the live inventory, in plain words, or '' when it's fine."""
    service = synced_by(path)
    if service:
        return (f"This folder is synced by {service}. Syncing can damage the live database, for example when two "
                f"computers open it. Choose a folder that isn't synced, and pick {service} as the place for backup "
                "copies instead.")
    kind = drive_kind(path)
    if kind:
        return (f"This folder is on a {kind} drive. If the drive disconnects, your inventory stops and can be "
                "damaged. If you have a NAS or an always-on computer, run YourInventory there instead, and use this "
                "drive for backup copies.")
    return ""


def copy_backup(backup, destination):
    """Copy one backup zip to the second place (USB, NAS folder, OneDrive...) and keep its newest 14 there.
    Only our own inventory-*.zip files are ever deleted. Returns the copy's path."""
    destination = Path(destination).expanduser()
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / Path(backup).name
    partial = target.with_suffix(".partial")
    shutil.copyfile(backup, partial)
    os.replace(partial, target)
    for old in sorted(destination.glob("inventory-*.zip"))[:-KEEP_COPIES]:
        old.unlink()
    return target
