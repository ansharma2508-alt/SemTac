from datetime import datetime
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "semtac.db"
BACKUP_DIR = BASE_DIR / "backups"

BACKUP_DIR.mkdir(exist_ok=True)

MAX_AUTO_BACKUPS = 15


def _safe_copy_sqlite(source_path: Path, dest_path: Path) -> None:
    """Safely back up a SQLite database using SQLite's online backup API."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(source_path), timeout=10)
    dst = sqlite3.connect(str(dest_path), timeout=10)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def create_backup(label: str = "manual", db_path: Path = DB_PATH,
                  backup_dir: Path = BACKUP_DIR) -> Path:
    """Create a timestamped SQLite backup and return its path."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found at {db_path}")

    safe_label = "".join(
        ch if ch.isalnum() or ch in ("-", "_") else "_"
        for ch in label.strip().lower()
    ) or "manual"

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"semtac_{safe_label}_{timestamp}.db"

    counter = 1
    while backup_path.exists():
        backup_path = backup_dir / f"semtac_{safe_label}_{timestamp}_{counter}.db"
        counter += 1

    _safe_copy_sqlite(db_path, backup_path)

    if safe_label == "auto":
        _prune_auto_backups(backup_dir)

    return backup_path


def _prune_auto_backups(backup_dir: Path = BACKUP_DIR,
                        keep: int = MAX_AUTO_BACKUPS) -> None:
    auto_backups = sorted(
        backup_dir.glob("semtac_auto_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old_file in auto_backups[keep:]:
        try:
            old_file.unlink()
        except OSError:
            pass


def ensure_daily_backup(db_path: Path = DB_PATH,
                        backup_dir: Path = BACKUP_DIR) -> Path | None:
    """Create one automatic backup per day if none exists yet for today."""
    if not db_path.exists():
        return None

    backup_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y%m%d")
    existing_today = list(backup_dir.glob(f"semtac_auto_{today}_*.db"))
    if existing_today:
        return None

    return create_backup("auto", db_path=db_path, backup_dir=backup_dir)


def list_backups(backup_dir: Path = BACKUP_DIR) -> list[dict]:
    """Return available backup files, newest first."""
    if not backup_dir.exists():
        return []

    files = sorted(
        backup_dir.glob("*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    result = []
    for path in files:
        stat = path.stat()
        kind = "Auto" if "_auto_" in path.name else (
            "Safety (pre-restore)" if "_pre_restore_" in path.name
            else "Pre-upgrade" if "_pre_upgrade_" in path.name
            else "Manual"
        )
        result.append({
            "name": path.name,
            "path": str(path),
            "kind": kind,
            "size_kb": round(stat.st_size / 1024, 1),
            "modified": datetime.fromtimestamp(stat.st_mtime).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
        })
    return result


def check_database_integrity(db_path: Path = DB_PATH) -> dict:
    """Run SQLite integrity check and foreign key check."""
    if not db_path.exists():
        return {
            "ok": False,
            "integrity": ["Database file not found"],
            "foreign_keys": [],
            "tables": {},
        }

    conn = sqlite3.connect(str(db_path), timeout=10)
    try:
        integrity = [
            row[0] for row in conn.execute("PRAGMA integrity_check").fetchall()
        ]
        fk_issues = [
            dict(table=row[0], rowid=row[1], parent=row[2], fkid=row[3])
            for row in conn.execute("PRAGMA foreign_key_check").fetchall()
        ]
        table_names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            ).fetchall()
        ]
        counts = {}
        for name in table_names:
            counts[name] = conn.execute(
                f'SELECT COUNT(*) FROM "{name}"'
            ).fetchone()[0]

        ok = integrity == ["ok"] and len(fk_issues) == 0
        return {
            "ok": ok,
            "integrity": integrity,
            "foreign_keys": fk_issues,
            "tables": counts,
        }
    finally:
        conn.close()


def restore_backup(backup_path: Path | str, db_path: Path = DB_PATH,
                   backup_dir: Path = BACKUP_DIR) -> Path:
    """
    Validate backup file, save a safety copy of the current DB,
    then restore the selected backup over the active DB.
    Returns path to the pre-restore safety backup.
    """
    src_path = Path(backup_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Backup file not found: {src_path}")

    check = check_database_integrity(src_path)
    if not check["ok"]:
        raise ValueError(
            f"Backup failed integrity check: {check['integrity']}"
        )

    safety_backup = create_backup(
        "pre_restore", db_path=db_path, backup_dir=backup_dir
    )
    _safe_copy_sqlite(src_path, db_path)
    return safety_backup
