from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import device_auth, get_device_or_404, require_admin
from app.core.audit import record_audit
from app.core.security import generate_api_key
from app.database.session import get_db
from app.models import DeviceCommunication, Streetlight
from app.schemas.device import DeviceCreate, DeviceCreated, DeviceOut, ShadowPatch, ShadowReport
from app.services.shadow import apply_desired, apply_report, shadow_view

router = APIRouter(tags=["devices"])


@router.post("/devices", response_model=DeviceCreated, status_code=201, dependencies=[Depends(require_admin)])
def create_device(body: DeviceCreate, db: Session = Depends(get_db)):
    if db.execute(select(Streetlight).where(Streetlight.uid == body.uid)).scalar_one_or_none():
        raise HTTPException(409, "device uid already exists")
    key, key_hash = generate_api_key()
    sl = Streetlight(**body.model_dump(), api_key_hash=key_hash)
    db.add(sl)
    db.flush()
    record_audit(db, "admin", "device.create", "streetlight", sl.uid)
    db.commit()
    return DeviceCreated(**DeviceOut.model_validate(sl).model_dump(), api_key=key)


@router.get("/devices", response_model=list[DeviceOut])
def list_devices(db: Session = Depends(get_db)):
    return db.execute(select(Streetlight).order_by(Streetlight.uid)).scalars().all()


@router.get("/devices/{uid}/status")
def device_status(uid: str, db: Session = Depends(get_db)):
    sl = get_device_or_404(uid, db)
    c = db.execute(select(DeviceCommunication).where(DeviceCommunication.streetlight_id == sl.id)).scalar_one_or_none()
    return {"uid": sl.uid, "connection_state": c.connection_state if c else "unknown",
            "last_seen_at": c.last_seen_at.isoformat() + "Z" if c and c.last_seen_at else None,
            "packets_received": c.packets_received if c else 0, "packets_duplicate": c.packets_duplicate if c else 0,
            "packets_dropped": c.packets_dropped if c else 0}


@router.post("/devices/{uid}/rotate-key", dependencies=[Depends(require_admin)])
def rotate_key(uid: str, db: Session = Depends(get_db)):
    sl = get_device_or_404(uid, db)
    key, key_hash = generate_api_key()
    sl.api_key_hash = key_hash
    record_audit(db, "admin", "device.rotate_key", "streetlight", sl.uid)
    db.commit()
    return {"uid": sl.uid, "api_key": key}


@router.get("/devices/{uid}/shadow")
def get_shadow(uid: str, db: Session = Depends(get_db)):
    return shadow_view(get_device_or_404(uid, db))


@router.put("/devices/{uid}/shadow/desired", dependencies=[Depends(require_admin)])
def put_desired(uid: str, body: ShadowPatch, db: Session = Depends(get_db)):
    sl = get_device_or_404(uid, db)
    try:
        apply_desired(sl, body.desired)
    except ValueError as e:
        raise HTTPException(422, str(e))
    record_audit(db, "admin", "shadow.desired", "streetlight", sl.uid, {"keys": sorted(body.desired)})
    db.commit()
    return shadow_view(sl)


@router.get("/device/shadow")
def device_get_shadow(sl: Streetlight = Depends(device_auth)):
    v = shadow_view(sl)
    return {"version": v["version"], "desired": v["desired"], "delta": v["delta"]}


@router.post("/device/shadow/report")
def device_report(body: ShadowReport, sl: Streetlight = Depends(device_auth), db: Session = Depends(get_db)):
    try:
        view = apply_report(sl, body.reported, body.version)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return view
