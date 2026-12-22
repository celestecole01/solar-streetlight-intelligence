from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.deps import check_source, get_device_or_404, require_admin
from app.core.audit import record_audit, verify_chain
from app.database.base import utcnow
from app.database.session import get_db
from app.models import EnergyRecord, Incident, SensorReading, Streetlight
from app.services.optimizer import Slot, optimize, plan_energy_wh
from app.services.peers import peer_compare
from app.services.shadow import apply_desired, shadow_view

router = APIRouter(tags=["fleet"])
ONLINE_WINDOW_S = 300
SEV_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


@router.get("/fleet/summary")
def summary(data_source: str = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    now = utcnow().replace(tzinfo=None)
    poles, gen, con, crit = [], 0.0, 0.0, 0
    for sl in db.execute(select(Streetlight).order_by(Streetlight.uid)).scalars():
        r = db.execute(select(SensorReading).where(SensorReading.streetlight_id == sl.id, SensorReading.data_source == data_source)
                       .order_by(SensorReading.recorded_at.desc()).limit(1)).scalar_one_or_none()
        incs = db.execute(select(Incident).where(Incident.streetlight_id == sl.id, Incident.data_source == data_source,
                                                  Incident.status.in_(["open", "acknowledged"]))).scalars().all()
        top = max((SEV_RANK[i.severity] for i in incs), default=0)
        crit += sum(1 for i in incs if i.severity == "CRITICAL")
        age = (now - r.ingested_at).total_seconds() if r else None
        conn = "no_data" if r is None else ("online" if age is not None and age <= ONLINE_WINDOW_S else "stale")
        health = "no_data" if r is None else "critical" if top >= 3 else "warning" if top >= 1 else ("ok" if conn == "online" else "stale")
        e = db.execute(select(EnergyRecord).where(EnergyRecord.streetlight_id == sl.id, EnergyRecord.data_source == data_source)
                       .order_by(EnergyRecord.bucket_date.desc()).limit(1)).scalar_one_or_none()
        if e:
            gen += e.generated_wh or 0; con += e.consumed_wh or 0
        poles.append({"uid": sl.uid, "name": sl.display_name, "zone": sl.zone_name, "latitude": sl.latitude, "longitude": sl.longitude,
                      "map_x": sl.map_x, "map_y": sl.map_y, "health": health, "connection": conn,
                      "open_incidents": len(incs), "top_severity": next((k for k, v in SEV_RANK.items() if v == top), None),
                      "priority": max((i.priority_score or 0 for i in incs), default=None) if incs else None,
                      "maintenance_until": sl.maintenance_until.isoformat() + "Z" if sl.maintenance_until else None,
                      "latest": None if r is None else {"recorded_at": r.recorded_at.isoformat() + "Z", "solar_w": r.solar_w,
                                                        "battery_v": r.battery_v, "led_w": r.led_w, "quality_flag": r.quality_flag},
                      "energy": None if e is None else {"date": e.bucket_date.date().isoformat(), "generated_wh": e.generated_wh,
                                                        "consumed_wh": e.consumed_wh, "coverage_pct": e.data_coverage_pct},
                      "data_source": data_source})
    online = sum(1 for p in poles if p["connection"] == "online")
    return {"data_source": data_source, "poles": poles, "pole_count": len(poles),
            "connectivity_pct": round(100 * online / len(poles), 1) if poles else None,
            "total_generated_wh": gen, "total_consumed_wh": con, "open_critical_incidents": crit,
            "energy_note": "Totals sum each pole's latest stored daily bucket; compute buckets in Energy Analytics."}


class Maintenance(BaseModel):
    until: AwareDatetime | None = None


@router.put("/devices/{uid}/maintenance", dependencies=[Depends(require_admin)])
def set_maintenance(uid: str, body: Maintenance, db: Session = Depends(get_db)):
    sl = get_device_or_404(uid, db)
    if body.until is not None and body.until <= datetime.now(timezone.utc):
        raise HTTPException(422, "maintenance window must end in the future")
    sl.maintenance_until = body.until.astimezone(timezone.utc).replace(tzinfo=None) if body.until else None
    record_audit(db, "admin", "device.maintenance", "streetlight", uid, {"until": body.until.isoformat() if body.until else None})
    db.commit()
    return {"uid": uid, "maintenance_until": sl.maintenance_until.isoformat() + "Z" if sl.maintenance_until else None}


class PlanIn(BaseModel):
    uid: str
    soc_assumed_pct: float = Field(ge=0, le=100)
    reserve_fraction: float = Field(default=0.2, ge=0, lt=1)
    min_pwm: float = Field(default=10, ge=0, le=100)
    slots: list[dict] | None = None


DEFAULT_SLOTS = [{"start_h": 18, "end_h": 22, "importance": 3}, {"start_h": 22, "end_h": 2, "importance": 2},
                 {"start_h": 2, "end_h": 6, "importance": 1}]


@router.post("/optimizer/plan")
def plan(body: PlanIn, db: Session = Depends(get_db)):
    sl = get_device_or_404(body.uid, db)
    raw = body.slots or DEFAULT_SLOTS
    try:
        slots = [Slot(float(s["start_h"]), float(s["end_h"]), float(s.get("importance", 1))) for s in raw]
        usable = sl.battery_nominal_v * sl.battery_nominal_ah * body.soc_assumed_pct / 100
        res = optimize(slots, usable, sl.led_rated_w, body.reserve_fraction, min_pwm=body.min_pwm)
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(422, str(e))
    cur = (sl.desired_config_json or {}).get("dimming_schedule")
    cur_wh = (sum(sl.led_rated_w * s["pwm"] / 100 * Slot(s["start_h"], s["end_h"]).hours for s in cur) if cur
              else plan_energy_wh(slots, [100.0] * len(slots), sl.led_rated_w))
    return res | {"uid": sl.uid, "current_schedule": cur, "current_energy_wh": round(cur_wh, 3),
                  "improvement_wh": round(cur_wh - res["estimated_energy_wh"], 3),
                  "inputs": {"battery_nominal_wh": sl.battery_nominal_v * sl.battery_nominal_ah, "assumed_soc_pct": body.soc_assumed_pct,
                             "usable_wh": round(usable, 2)},
                  "assumption_note": "State of charge is an operator-supplied assumption; it is NOT inferred from voltage."}


class ApplyIn(BaseModel):
    uid: str
    slots: list[dict]
    confirm: bool = False


@router.post("/optimizer/apply", dependencies=[Depends(require_admin)])
def apply(body: ApplyIn, db: Session = Depends(get_db)):
    if body.confirm is not True:
        raise HTTPException(422, "confirm must be true")
    sl = get_device_or_404(body.uid, db)
    try:
        sched = [{"start_h": float(s["start_h"]), "end_h": float(s["end_h"]), "pwm": float(s["pwm_pct"])} for s in body.slots]
        cap = (sl.desired_config_json or {}).get("led_max_pwm_pct", 100)
        if any(s["pwm"] > cap for s in sched):
            raise ValueError(f"a slot exceeds the configured led_max_pwm_pct ({cap})")
        apply_desired(sl, {"dimming_schedule": sched})
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(422, str(e))
    record_audit(db, "admin", "optimizer.apply", "streetlight", sl.uid, {"schedule": sched, "version": sl.shadow_version})
    db.commit()
    return shadow_view(sl) | {"note": "Device must acknowledge this version; local safety rules always take precedence."}


@router.get("/analytics/peers")
def peers(data_source: str = Query(...), day: date = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    rows = db.execute(select(EnergyRecord, Streetlight).join(Streetlight, EnergyRecord.streetlight_id == Streetlight.id).where(
        EnergyRecord.data_source == data_source, EnergyRecord.bucket_date == datetime.combine(day, time.min))).all()
    res = peer_compare([{"uid": s.uid, "generated_wh": r.generated_wh or 0, "panel_rated_w": s.panel_rated_w,
                         "coverage_pct": r.data_coverage_pct or 0} for r, s in rows])
    return {"data_source": data_source, "date": day.isoformat(), "results": res}


@router.get("/system/audit/verify")
def audit_verify(db: Session = Depends(get_db)):
    return verify_chain(db)
