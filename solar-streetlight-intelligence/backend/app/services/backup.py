"""SQLite online backup (safe while the app is running) with verification."""
import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _tables(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")]


def backup_database(src_path: Path, dest_dir: Path, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"ssi-backup-{now.strftime('%Y%m%dT%H%M%SZ')}.db"
    src = sqlite3.connect(str(src_path), timeout=10)          # normal open: a read-only WAL open can fail when -shm is absent
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)                                  # consistent snapshot via SQLite online backup API
        dst.commit()
        src_counts = {t: src.execute(f'select count(*) from "{t}"').fetchone()[0] for t in _tables(src)}
    finally:
        dst.close(); src.close()
    return {"path": str(dest), **verify_backup(dest, src_counts)}


def verify_backup(path: Path, expected_counts: dict | None = None) -> dict:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)     # file:///C:/... on Windows; static file
    try:
        integrity = conn.execute("pragma integrity_check").fetchone()[0]
        counts = {t: conn.execute(f'select count(*) from "{t}"').fetchone()[0] for t in _tables(conn)}
    finally:
        conn.close()
    mismatched = {t: (expected_counts[t], counts.get(t)) for t in (expected_counts or {}) if counts.get(t) != expected_counts[t]}
    return {"integrity_check": integrity, "table_counts": counts, "row_count_mismatches": mismatched,
            "size_bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": integrity == "ok" and not mismatched}
