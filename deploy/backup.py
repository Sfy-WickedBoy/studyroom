"""Make an online SQLite backup (including committed WAL pages) on the server."""

import os
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory


def snapshot(source: Path, destination: Path) -> Path:
    if not source.is_file():
        raise FileNotFoundError(source)
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    if destination.is_symlink() or destination.stat().st_mode & 0o077:
        raise PermissionError("Use a private backup folder (0700).")
    label = datetime.now(UTC).strftime("studyroom-%Y%m%dT%H%M%S-%fZ.sqlite3")
    target = destination / label
    with TemporaryDirectory(dir=destination) as temp:
        staging = Path(temp) / label
        uri = source.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=30)) as live:
            pages = live.execute("PRAGMA page_count").fetchone()[0]
            size = live.execute("PRAGMA page_size").fetchone()[0]
            if shutil.disk_usage(destination).free < pages * size + 1024**3:
                raise OSError("Insufficient free disk space for a backup.")
            with closing(sqlite3.connect(staging)) as saved:
                live.backup(saved, pages=256)
                if saved.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise sqlite3.DatabaseError("Backup did not pass the SQLite consistency check.")
                if saved.execute("PRAGMA foreign_key_check").fetchone():
                    raise sqlite3.DatabaseError("Backup contains invalid references.")
                saved.execute("SELECT id FROM users LIMIT 1")
        staging.chmod(0o600)
        os.link(staging, target)
    return target


if __name__ == "__main__":
    os.umask(0o077)
    print(snapshot(Path("/var/lib/studyroom/studyroom.sqlite3"), Path("/var/backups/studyroom")))
