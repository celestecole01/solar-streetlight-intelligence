import importlib.util
import shutil
import sqlite3
from app.schemas.system import CapabilityOut


def _mod(name: str, optional: bool = True) -> CapabilityOut:
    ok = importlib.util.find_spec(name) is not None
    return CapabilityOut(name=name, available=ok, optional=optional,
                         detail="installed" if ok else "not installed")


def detect_capabilities() -> list[CapabilityOut]:
    caps = [_mod(m, optional=False) for m in ("fastapi", "sqlalchemy", "alembic", "pydantic")]
    caps += [_mod(m) for m in ("sklearn", "reportlab", "serial", "elftools", "intelhex", "esptool")]
    caps.append(CapabilityOut(name="sqlite", available=True, optional=False, detail=sqlite3.sqlite_version))
    for tool in ("binwalk", "ghidraRun"):
        p = shutil.which(tool)
        caps.append(CapabilityOut(name=tool, available=p is not None, detail=p or "not on PATH"))
    return caps
