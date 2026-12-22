"""DB-backed assembly of KPI inputs, maintenance queue, degradation trends and ML features."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.ml.trend import trend_analysis
from app.models import EnergyRecord, Incident, SensorReading, Streetlight, WorkOrder
from app.services.kpis import compute_kpis
from app.services.peers import peer_compare
from app.services.priority import priority_score, rank_queue


def _epoch(d: datetime) -> float:
    return d.replace(tzinfo=timezone.utc).timestamp()


def kpis(db: Session, data_source: str, days: int = 30) -> dict:
    end = utcnow(); start = end - timedelta(days=days)
    rows = db.execute(select(WorkOrder, Incident, Streetlight).join(Incident, WorkOrder.incident_id == Incident.id, isouter=True)
                      .join(Streetlight, WorkOrder.streetlight_id == Streetlight.id)
                      .where((Incident.data_source == data_source) | (Incident.id.is_(None)))).all()
    wos = [{"uid": sl.uid, "outcome": w.technician_outcome, "created_at": _epoch(w.created_at),
            "closed_at": _epoch(w.closed_at) if w.closed_at else None,
            "root_cause": inc.root_cause_type if inc else None, "est_wh": w.estimated_wh_recovered} for w, inc, sl in rows]
    n = db.execute(select(func.count(Streetlight.id))).scalar_one()
    return compute_kpis(wos, start.timestamp(), end.timestamp(), n) | {"data_source": data_source, "period_days": days}


def blackout_risk_for(sl: Streetlight, root_cause: str) -> str | None:
    return {"battery_degradation": "high", "parasitic_load": "medium", "charge_controller": "medium",
            "panel_soiling_or_shading": "low"}.get(root_cause)


def maintenance_queue(db: Session, data_source: str) -> list[dict]:
    now = utcnow().replace(tzinfo=None)
    items = []
    for inc in db.execute(select(Incident).where(Incident.data_source == data_source,
                                                 Incident.status.in_(["open", "acknowledged"]))).scalars():
        sl = db.get(Streetlight, inc.streetlight_id)
        recur = db.execute(select(func.count(Incident.id)).where(
            Incident.streetlight_id == sl.id, Incident.root_cause_type == inc.root_cause_type,
            Incident.opened_at >= now - timedelta(days=30), Incident.id != inc.id)).scalar_one()
        conf = (inc.evidence_json or {}).get("confidence", 0.5)
        pr = priority_score(inc.severity, (now - inc.opened_at).total_seconds() / 3600, blackout_risk_for(sl, inc.root_cause_type),
                            recur, sl.criticality_score or 5, conf)
        inc.priority_score, inc.priority_breakdown_json = pr["score"], pr
        items.append({"incident_id": inc.id, "uid": sl.uid, "zone": sl.zone_name, "root_cause_type": inc.root_cause_type,
                      "severity": inc.severity, "verification_status": inc.verification_status, "priority": pr,
                      "probable": True})
    db.flush()
    return rank_queue(items)


def daily_series(db: Session, sl: Streetlight, data_source: str, days: int = 90) -> dict:
    since = date.today() - timedelta(days=days)
    recs = db.execute(select(EnergyRecord).where(EnergyRecord.streetlight_id == sl.id, EnergyRecord.data_source == data_source,
                                                 EnergyRecord.bucket_date >= datetime.combine(since, datetime.min.time()))
                      .order_by(EnergyRecord.bucket_date)).scalars().all()
    return {"recs": recs, "origin": recs[0].bucket_date if recs else None}


def degradation(db: Session, sl: Streetlight, data_source: str, days: int = 90) -> dict:
    s = daily_series(db, sl, data_source, days)
    recs = s["recs"]
    if not recs:
        return {"uid": sl.uid, "data_source": data_source, "trends": {}, "note": "no daily energy records; compute energy first"}
    t0 = recs[0].bucket_date
    def x(r): return (r.bucket_date - t0).days
    cov = sum(r.data_coverage_pct or 0 for r in recs) / len(recs)
    good = [r for r in recs if (r.data_coverage_pct or 0) >= 70]
    solar = [(x(r), r.evidence_json["clear_sky_ratio"]) for r in good if "clear_sky_ratio" in (r.evidence_json or {})]
    runtime = [(x(r), r.runtime_hours) for r in good if r.runtime_hours is not None]
    since = datetime.combine(date.today() - timedelta(days=days), datetime.min.time())
    day = func.date(SensorReading.recorded_at)
    bv = db.execute(select(day, func.avg(SensorReading.battery_v)).where(
        SensorReading.streetlight_id == sl.id, SensorReading.data_source == data_source, SensorReading.quality_flag == "valid",
        SensorReading.recorded_at >= since, SensorReading.battery_v.is_not(None)).group_by(day)).all()
    bvp = [((datetime.fromisoformat(d) - t0).days, v) for d, v in bv]
    def tr(pts, **kw):
        return trend_analysis([p[0] for p in pts], [p[1] for p in pts], cov, **kw)
    return {"uid": sl.uid, "data_source": data_source, "trends": {
        "solar_yield_clear_sky_ratio": tr(solar, kind="solar_yield"), "led_runtime_hours": tr(runtime, kind="runtime"),
        "battery_mean_voltage": tr(bvp, threshold=11.8, kind="battery_voltage")}}


def ml_feature_rows(db: Session, data_source: str) -> list[dict]:
    recs = db.execute(select(EnergyRecord, Streetlight).join(Streetlight, EnergyRecord.streetlight_id == Streetlight.id)
                      .where(EnergyRecord.data_source == data_source).order_by(EnergyRecord.bucket_date)).all()
    by_day: dict = {}
    for r, sl in recs:
        by_day.setdefault(r.bucket_date, []).append((r, sl))
    rows = []
    for d, items in by_day.items():
        peers = peer_compare([{"uid": sl.uid, "generated_wh": r.generated_wh or 0, "panel_rated_w": sl.panel_rated_w,
                               "coverage_pct": r.data_coverage_pct or 0} for r, sl in items], min_peers=2)
        res = {p["uid"]: p["residual_pct"] for p in peers}
        for r, sl in items:
            rows.append({"date": d.toordinal(), "uid": sl.uid, "clear_sky_ratio": (r.evidence_json or {}).get("clear_sky_ratio"),
                         "peer_residual_pct": res.get(sl.uid), "consumed_wh": r.consumed_wh, "runtime_hours": r.runtime_hours,
                         "charge_hours": r.charge_hours, "data_coverage_pct": r.data_coverage_pct})
    return rows
