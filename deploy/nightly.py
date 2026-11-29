"""Keep one completed local inventory backup per UTC night, retrying failures."""

import datetime as dt
import subprocess
import sys
import time
from pathlib import Path


def main():
    destination = Path("/backups")
    marker = destination / ".last-nightly-utc"
    while True:
        now = dt.datetime.now(dt.timezone.utc)
        scheduled_day = (now - dt.timedelta(hours=2)).date().isoformat()
        last_success = marker.read_text().strip() if marker.exists() else ""
        if last_success != scheduled_day:
            result = subprocess.run(
                [sys.executable, "manage.py", "inventory_backup", "--directory", str(destination)]
            )
            if result.returncode:
                print("Backup failed; retrying in 15 minutes.", flush=True)
                time.sleep(15 * 60)
                continue
            temporary = marker.with_suffix(".pending")
            temporary.write_text(scheduled_day)
            temporary.replace(marker)
        time.sleep(60)


if __name__ == "__main__":
    main()
