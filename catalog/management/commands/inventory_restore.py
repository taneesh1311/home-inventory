import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile
from django.core.management.base import BaseCommand,CommandError
from .inventory_backup import filehash

class Command(BaseCommand):
    help="Verify and restore a backup into an empty directory."
    def add_arguments(self,p):
        p.add_argument("archive",type=Path);p.add_argument("--directory",required=True,type=Path)
    def handle(self,*args,**options):
        dst=options["directory"].resolve()
        if dst.exists() and any(dst.iterdir()):raise CommandError("Restore to an empty folder.")
        dst.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dst.parent) as temp, ZipFile(options["archive"]) as z:
            stage=Path(temp)/"restore";stage.mkdir();manifest=json.loads(z.read("manifest.json"))
            if "inventory.sqlite3" not in manifest:raise CommandError("Missing database.")
            for name,expected in manifest.items():
                to=(stage/name).resolve()
                if not to.is_relative_to(stage) or to==stage:raise CommandError("Invalid archive path.")
                to.parent.mkdir(exist_ok=True,parents=True)
                with z.open(name) as src,to.open("xb") as out:shutil.copyfileobj(src,out)
                if filehash(to)!=expected:raise CommandError("Backup checksum failed.")
            if dst.exists():dst.rmdir()
            stage.replace(dst)
        self.stdout.write(str(dst))
