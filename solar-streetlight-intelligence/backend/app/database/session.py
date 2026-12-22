from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


def _apply_sqlite_pragmas(dbapi_conn, _record) -> None:
    # Take transaction control away from pysqlite (SQLAlchemy's documented recipe). Without this, SAVEPOINT
    # (Session.begin_nested) misbehaves: RELEASE of the outermost savepoint can silently COMMIT the outer transaction.
    dbapi_conn.isolation_level = None
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.close()


def _emit_begin(conn) -> None:
    conn.exec_driver_sql("BEGIN")


def configure_sqlite(eng: Engine) -> Engine:
    """Single place that makes a SQLite engine safe for this app (also used by the test fixtures)."""
    event.listen(eng, "connect", _apply_sqlite_pragmas)
    event.listen(eng, "begin", _emit_begin)
    return eng


def make_engine(url: str | None = None) -> Engine:
    url = url or settings.database_url
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.replace("sqlite:///", "", 1)).parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(url, **kwargs)
    return configure_sqlite(eng) if url.startswith("sqlite") else eng


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
