from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import check_source, get_device_or_404
from app.database.session import get_db
from app.services.energy_service import compute_daily_energy

router = APIRouter(tags=["energy"])


@router.get("/devices/{uid}/energy/daily")
def daily(uid: str, day: date = Query(...), data_source: str = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    sl = get_device_or_404(uid, db)
    rec = compute_daily_energy(db, sl, day, data_source)
    db.commit()
    return {"uid": uid, "date": day.isoformat(), "data_source": data_source,
            "verification_status": rec.verification_status, "calculation_version": rec.calculation_version,
            "generated_wh": rec.generated_wh, "consumed_wh": rec.consumed_wh, "net_balance_wh": rec.net_balance_wh,
            "expected_wh_clear_sky_estimate": rec.expected_wh, "performance_ratio": rec.performance_ratio,
            "charge_hours": rec.charge_hours, "runtime_hours": rec.runtime_hours, "peak_solar_w": rec.peak_solar_w,
            "data_coverage_pct": rec.data_coverage_pct, "evidence": rec.evidence_json,
            "limitations": rec.limitations_json}
