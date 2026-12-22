import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from app.config import settings
from app.core.capabilities import detect_capabilities
from app.database.base import Base
from app import state
from app.api.v1 import router as v1_router
from app.database.session import SessionLocal, engine
from app.simulator.runner import SimRunner
from app import models  # noqa: F401  (register tables)
from app.schemas.system import CapabilitiesOut, HealthOut, SystemStatusOut


@asynccontextmanager
async def lifespan(_: FastAPI):
    state.hub.bind_loop(asyncio.get_running_loop())
    try:
        with SessionLocal() as _db:
            from app.services.diagnostics_service import ensure_seed_rules
            ensure_seed_rules(_db)
            _db.commit()
    except Exception:                       # most likely: migrations have not been run yet. Health endpoints must still work.
        log.exception("could not seed diagnostic rules (run `alembic upgrade head`)")
    state.runner = SimRunner(SessionLocal, state.hub)
    try:
        yield
    finally:
        await state.runner.stop()


log = logging.getLogger(__name__)
app = FastAPI(title="Solar Streetlight Intelligence", version=settings.app_version, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_methods=["*"], allow_headers=["*"])
api = APIRouter(prefix="/api/v1")


@api.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    return HealthOut(status="ok", version=settings.app_version)


@api.get("/system/status", response_model=SystemStatusOut)
def system_status() -> SystemStatusOut:
    with engine.connect() as c:
        ok = c.execute(text("PRAGMA quick_check")).scalar() == "ok"
        wal = str(c.execute(text("PRAGMA journal_mode")).scalar()).lower() == "wal"
        fk = bool(c.execute(text("PRAGMA foreign_keys")).scalar())
        tables = len([t for t in inspect(c).get_table_names() if t in Base.metadata.tables])
    return SystemStatusOut(version=settings.app_version, database_ok=ok, wal_mode=wal,
                           foreign_keys=fk, table_count=tables, host=settings.host, port=settings.port)


@api.get("/system/capabilities", response_model=CapabilitiesOut)
def capabilities() -> CapabilitiesOut:
    return CapabilitiesOut(capabilities=detect_capabilities())


api.include_router(v1_router)
app.include_router(api)
