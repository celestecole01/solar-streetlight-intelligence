import sqlite3, sys
from pathlib import Path
p = Path(__file__).resolve().parents[1] / "data" / "database" / "ssi.db"
if not p.exists():
    print("missing"); sys.exit(2)
c = sqlite3.connect(p)
mode = c.execute("PRAGMA journal_mode").fetchone()[0]
qc = c.execute("PRAGMA quick_check").fetchone()[0]
fk = len(c.execute("PRAGMA foreign_key_check").fetchall())
n = c.execute("select count(*) from sqlite_master where type='table' and name not in ('alembic_version') and name not like 'sqlite_%'").fetchone()[0]
print(mode, qc, n, f"fk_violations={fk}")
