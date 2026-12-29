# sqlite-backup

**Stop caring whether last night's SQLite backup is any good.** A copy is checked before it replaces anything, one is kept per UTC day,
and restore takes the newest one that verifies instead of the newest one that exists.

Default view: `backup(db, directory)` writes today's verified copy; `restore(db, directory)` brings back the newest one that verifies.
Opt-ins: `keep`, `clock`, `min_bytes`; `drill` and `verify` for a scheduled proof that a backup restores.

```python
from pathlib import Path
import sqlite_backup as sb

made = sb.backup(Path("run.db"), Path("backups"), keep=7)   # Path, or None when today's exists
sb.restore(Path("run.db"), Path("backups"))                  # the backup used, or None (file untouched)
sb.drill(Path("run.db"), Path("backups"))                    # "" when the newest backup restores, else why not
sb.verify(Path("backups/run.db.20261216.bak"))               # "" when sound, else why not
```

## Rules

- **Verified before swapped.** `VACUUM INTO` a temp file in the backup directory, a size floor (`min_bytes`) and `PRAGMA quick_check`,
  then `replace`. A copy that fails raises `BackupError`, the temp file is removed and no backup is touched.
- **One per UTC day, by file name** (`<db name>.<YYYYMMDD>.bak`). A second call that day returns `None`. The `keep` newest backups of
  that file are kept; other files' backups in the directory are left alone.
- **Restore** picks the newest backup that verifies; with none, the file is left as it is. Otherwise the damaged file and its
  `-wal`/`-shm` are set aside (`sqlite-sidecar` `set_aside`), the backup is copied beside it and swapped in, and one open puts it back in WAL mode.
  Nothing may have the file open meanwhile.
- **Drill** judges only the newest backup, on a temp copy, with a full `integrity_check`: falling back would hide a bad latest.
- One `process-lock` in the backup directory means backup, restore and drill never run together.

Not a replication or point-in-time tool: a backup is the last UTC day's snapshot. Not a repair: a damaged file is set aside, never fixed.
