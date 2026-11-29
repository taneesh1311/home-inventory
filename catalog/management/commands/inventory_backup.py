import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from zipfile import ZipFile,ZIP_DEFLATED
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError

def filehash(path):
    with path.open("rb") as src:return hashlib.file_digest(src,"sha256").hexdigest()

class Command(BaseCommand):
    help="Snapshot the SQLite database and only the immutable files it references."
    def add_arguments(self,p):p.add_argument("--directory",required=True,type=Path)
    def handle(self,*args,**options):
        dest=options["directory"].resolve();dest.mkdir(parents=True,exist_ok=True)
        backups=settings.INVENTORY_BACKUPS;data=settings.DATA.resolve()
        # The desktop app keeps its Backups folder inside the household folder; nothing else may sit in the live data.
        if dest.is_relative_to(data) and dest!=backups:raise CommandError("Choose a backup folder outside the live data folder.")
        with tempfile.TemporaryDirectory(dir=dest) as work:
            snap=Path(work)/"inventory.sqlite3";archive=Path(work)/"backup.zip"
            with sqlite3.connect(settings.DATA/"inventory.sqlite3") as source, sqlite3.connect(snap) as target:
                source.backup(target)
                rows=target.execute("select pages,preview from catalog_document").fetchall()
            source.close();target.close()
            names={p["path"] for pages,_ in rows for p in json.loads(pages)}
            names.update(preview for _,preview in rows if preview)
            branding=Path(settings.INVENTORY_FOLDERS["branding"])
            for extra in [Path("branding.json"),*sorted((settings.DATA/branding).glob("*.png")),*sorted((settings.DATA/branding).glob("*.ico"))]:
                extra=extra.relative_to(settings.DATA) if extra.is_absolute() else extra
                if (settings.DATA/extra).is_file():names.add(extra.as_posix())
            manifest={}
            with ZipFile(archive,"w",ZIP_DEFLATED) as z:
                for name in sorted(names|{"inventory.sqlite3"}):
                    path=snap if name=="inventory.sqlite3" else (settings.DATA/name).resolve()
                    if path!=snap and not path.is_relative_to(data):raise CommandError("Invalid document path.")
                    manifest[name]=filehash(path);z.write(path,name)
                z.writestr("manifest.json",json.dumps(manifest))
            path=dest/("inventory-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".zip")
            archive.replace(path)
        self.stdout.write(str(path))
