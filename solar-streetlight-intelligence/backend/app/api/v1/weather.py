from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.core.audit import record_audit
from app.database.session import get_db
from app.services import weather_service as ws

router = APIRouter(tags=["weather"])


@router.get("/weather/status")
def weather_status(db: Session = Depends(get_db)):
    return ws.status(db)


@router.post("/weather/sync", dependencies=[Depends(require_admin)])
def weather_sync(zone: str | None = Query(default=None), force: bool = False, db: Session = Depends(get_db)):
    """Synchronous on purpose (runs in the threadpool). Always returns 200 with per-zone statuses; network failures
    are reported in the body, never as a server error, because the platform works without this integration."""
    results = [ws.sync_zone(db, zone, force=force)] if zone else ws.sync_all(db, force=force)
    record_audit(db, "admin", "weather.sync", "weather", zone or "all", {"statuses": [r["status"] for r in results]})
    db.commit()
    return {"results": results}
