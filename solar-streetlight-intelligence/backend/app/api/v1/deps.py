from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import state
from app.config import settings
from app.core.security import verify_api_key
from app.database.session import get_db
from app.models import Streetlight
from app.schemas.enums import DataSource

DS = {e.value for e in DataSource}


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if settings.admin_token and x_admin_token != settings.admin_token:
        raise HTTPException(401, "admin token required")


def device_auth(x_device_uid: str | None = Header(default=None), x_api_key: str | None = Header(default=None),
                db: Session = Depends(get_db)) -> Streetlight:
    sl = db.execute(select(Streetlight).where(Streetlight.uid == (x_device_uid or ""))).scalar_one_or_none()
    # identical 401 for unknown device and wrong key: no device enumeration
    if sl is None or not verify_api_key(x_api_key, sl.api_key_hash):
        raise HTTPException(401, "invalid device credentials")
    if not state.limiter.allow(sl.uid):
        raise HTTPException(429, "rate limit exceeded", headers={"Retry-After": str(int(state.limiter.retry_after(sl.uid)) + 1)})
    return sl


def get_device_or_404(uid: str, db: Session) -> Streetlight:
    sl = db.execute(select(Streetlight).where(Streetlight.uid == uid)).scalar_one_or_none()
    if sl is None:
        raise HTTPException(404, "device not found")
    return sl


def check_source(value: str) -> str:
    if value not in DS:
        raise HTTPException(422, f"data_source must be one of {sorted(DS)}")
    return value
