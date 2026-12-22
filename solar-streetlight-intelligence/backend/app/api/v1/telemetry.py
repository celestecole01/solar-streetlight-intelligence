from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import check_source, get_device_or_404
from app.database.session import get_db
from app.models import SensorReading, Streetlight

router = APIRouter(tags=["telemetry"])


def _row(r: SensorReading, uid: str) -> dict:
    return {"uid": uid, "recorded_at": r.recorded_at.isoformat() + "Z", "sequence_no": r.sequence_no,
            "solar_w": r.solar_w, "battery_v": r.battery_v, "led_w": r.led_w, "led_pwm_pct": r.led_pwm_pct,
            "led_state": r.led_state, "temp_c": r.temp_c, "quality_flag": r.quality_flag,
            "data_source": r.data_source, "verification_status": r.verification_status}


@router.get("/telemetry/latest")
def latest(data_source: str = Query(...), db: Session = Depends(get_db)):
    """One latest reading per device for ONE data source (required: sources are never mixed)."""
    check_source(data_source)
    out = []
    for sl in db.execute(select(Streetlight).order_by(Streetlight.uid)).scalars():
        r = db.execute(select(SensorReading).where(SensorReading.streetlight_id == sl.id,
                       SensorReading.data_source == data_source).order_by(SensorReading.recorded_at.desc()).limit(1)
                       ).scalar_one_or_none()
        if r:
            out.append(_row(r, sl.uid))
    return {"data_source": data_source, "readings": out}


@router.get("/devices/{uid}/readings")
def readings(uid: str, data_source: str = Query(...), limit: int = Query(100, ge=1, le=2000),
             db: Session = Depends(get_db)):
    check_source(data_source)
    sl = get_device_or_404(uid, db)
    rows = db.execute(select(SensorReading).where(SensorReading.streetlight_id == sl.id,
                      SensorReading.data_source == data_source).order_by(SensorReading.recorded_at.desc())
                      .limit(limit)).scalars().all()
    return {"uid": uid, "data_source": data_source, "readings": [_row(r, uid) for r in reversed(rows)]}
