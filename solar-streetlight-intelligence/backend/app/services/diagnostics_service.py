"""Runs the rule engine over stored telemetry and maintains faults/incidents. DB code (needs SQLAlchemy).

Replay model: for each pole the last `window_hours` of readings are replayed through every enabled rule's
TemporalState; rules still active at the end of the window are 'active faults'. Faults and incidents are
de-duplicated against rows already stored, so repeated runs are idempotent."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.diagnostics.context import add_peer_residuals, build_contexts
from app.diagnostics.correlator import correlate, find_duplicate, suppressed
from app.diagnostics.seed_rules import SEED_RULES
from app.diagnostics.triage import analyze
from app.dsl import compile_rule
from app.dsl.runtime import TemporalState, evaluate_condition
from app.dsl.semantics import FIELDS
from app.models import DiagnosticRule, FaultEvent, Incident, SensorReading, Streetlight
from app.services.readings import NUMERIC

CLEAR_AFTER_SEC = 600.0


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def ensure_seed_rules(db: Session) -> int:
    if db.execute(select(DiagnosticRule.id).limit(1)).first():
        return 0
    n = 0
    for name, src in SEED_RULES:
        c = compile_rule(src)
        assert c.valid, f"seed rule {name!r} is invalid: {c.errors}"
        db.add(DiagnosticRule(name=name, dsl_expression=src, fault_type=c.rule.fault_type, severity=c.rule.severity,
                              persistence_sec=int(c.rule.for_sec), is_enabled=True, version=1))
        n += 1
    db.flush()
    return n


def load_readings(db: Session, sl: Streetlight, source: str, since: datetime, until: datetime | None = None) -> list[dict]:
    q = select(SensorReading).where(SensorReading.streetlight_id == sl.id, SensorReading.data_source == source,
                                    SensorReading.recorded_at >= _naive(since))
    if until is not None:
        q = q.where(SensorReading.recorded_at <= _naive(until))
    out = []
    for r in db.execute(q.order_by(SensorReading.recorded_at)).scalars():
        d = {k: getattr(r, k) for k in NUMERIC}
        d.update(t=r.recorded_at.replace(tzinfo=timezone.utc).timestamp(), led_state=r.led_state,
                 rssi_dbm=r.rssi_dbm, boot_id=r.boot_id, quality_flag=r.quality_flag)
        out.append(d)
    return out


def profile_of(sl: Streetlight) -> dict:
    return {"lat": sl.latitude if sl.latitude is not None else 9.97, "lon": sl.longitude if sl.longitude is not None else 76.28,
            "panel_rated_w": sl.panel_rated_w, "battery_nominal_v": sl.battery_nominal_v, "led_rated_w": sl.led_rated_w}


def run_diagnostics(db: Session, data_source: str, now: datetime | None = None, window_hours: int = 24) -> dict:
    now = now or utcnow()
    ensure_seed_rules(db)
    rules = []
    for r in db.execute(select(DiagnosticRule).where(DiagnosticRule.is_enabled.is_(True))).scalars():
        c = compile_rule(r.dsl_expression)             # re-validated on every load; never trusted from storage
        if c.valid:
            rules.append((r, c.rule))
    poles = db.execute(select(Streetlight).where(Streetlight.status != "decommissioned")).scalars().all()
    data, ctx_by = {}, {}
    since = now - timedelta(hours=window_hours)
    for sl in poles:
        rs = load_readings(db, sl, data_source, since)
        if rs:
            data[sl.uid] = (sl, rs)
            ctx_by[sl.uid] = build_contexts(rs, profile_of(sl))
    add_peer_residuals(ctx_by)
    summary = {"data_source": data_source, "poles_evaluated": len(data), "faults_created": 0, "incidents_created": 0,
               "incidents_updated": 0, "suppressed_poles": [], "window_hours": window_hours}
    open_incidents = [{"uid": sl.uid, "root_cause_type": i.root_cause_type, "status": i.status, "row": i}
                      for sl in poles for i in db.execute(select(Incident).where(
                          Incident.streetlight_id == sl.id, Incident.data_source == data_source,
                          Incident.status.in_(["open", "acknowledged"]))).scalars()]
    for uid, (sl, rs) in data.items():
        ctxs = ctx_by[uid]
        active = []
        for rule_row, rule in rules:
            st = TemporalState(rule.for_sec, CLEAR_AFTER_SEC)
            for c in ctxs:
                st.update(c["t"], evaluate_condition(rule, c))
            fires = st.active
            started = st.started_at
            if not fires and rule.condition is not None:
                from app.dsl import validate_source
                used = set(validate_source(rule_row.dsl_expression)["ast_summary"]["fields_used"])
                if used == {"data_age_sec"}:               # heartbeat rule: evaluate against "now"
                    age = now.timestamp() - ctxs[-1]["t"]
                    if evaluate_condition(rule, {"data_age_sec": age, "t": now.timestamp()}):
                        fires, started = True, now.timestamp()
            if fires:
                active.append({"rule": rule_row, "fault_type": rule.fault_type, "severity": rule.severity, "started_at": started})
        active_rule_ids = {a["rule"].id for a in active}
        for ev in db.execute(select(FaultEvent).where(FaultEvent.streetlight_id == sl.id, FaultEvent.cleared_at.is_(None),
                                                      FaultEvent.data_source == data_source)).scalars():
            if ev.rule_id not in active_rule_ids:
                ev.cleared_at = _naive(now)
        if suppressed(sl.maintenance_until.replace(tzinfo=timezone.utc).timestamp() if sl.maintenance_until else None, now.timestamp()):
            summary["suppressed_poles"].append(uid)
            continue
        fault_rows = {}
        for a in active:
            # One open FaultEvent per (pole, rule). The replayed start time can drift as the 24 h window slides, so it must
            # not be part of the identity; otherwise a long-running fault would be re-created (and re-counted) every run.
            ev = db.execute(select(FaultEvent).where(FaultEvent.streetlight_id == sl.id, FaultEvent.rule_id == a["rule"].id,
                                                     FaultEvent.cleared_at.is_(None))).scalars().first()
            if ev is None:
                det = _naive(datetime.fromtimestamp(a["started_at"], tz=timezone.utc))
                ev = FaultEvent(streetlight_id=sl.id, rule_id=a["rule"].id, fault_type=a["fault_type"], severity=a["severity"],
                                detection_method="rule_dsl", observed_condition=a["rule"].dsl_expression,
                                evidence_json={"rule": a["rule"].name, "rule_version": a["rule"].version,
                                               "window_hours": window_hours, "persistence_sec": a["rule"].persistence_sec},
                                verification_status="inferred", data_source=data_source, detected_at=det, confidence=0.5)
                db.add(ev)
                summary["faults_created"] += 1
            fault_rows[a["fault_type"]] = ev
        db.flush()
        if not active:
            continue
        triage = analyze(rs[-60:], profile_of(sl))
        covered: set[str] = set()
        for cand in correlate([{"fault_type": a["fault_type"], "severity": a["severity"]} for a in active]):
            if set(cand["correlated_faults"]) <= covered:
                continue
            covered |= set(cand["correlated_faults"])
            evidence = {"faults": [{"type": t, "rule_id": fault_rows[t].rule_id, "detected_at": fault_rows[t].detected_at.isoformat()}
                                   for t in cand["correlated_faults"] if t in fault_rows],
                        "triage": triage, "ruled_out": cand["ruled_out"], "checklist": cand["checklist"], "notes": cand["notes"],
                        "confidence": cand["confidence"], "limitations": cand["limitations"], "window_hours": window_hours}
            dup = find_duplicate(open_incidents, uid, cand["root_cause_type"])
            if dup:
                inc = dup["row"]
                inc.correlated_fault_count, inc.evidence_json, inc.severity = cand["correlated_fault_count"], evidence, cand["severity"]
                summary["incidents_updated"] += 1
            else:
                inc = Incident(streetlight_id=sl.id, root_cause_type=cand["root_cause_type"], severity=cand["severity"],
                               status="open", correlated_fault_count=cand["correlated_fault_count"],
                               summary="Probable: " + cand["description"], evidence_json=evidence,
                               data_source=data_source, verification_status="inferred", opened_at=_naive(now))
                db.add(inc)
                db.flush()
                open_incidents.append({"uid": uid, "root_cause_type": inc.root_cause_type, "status": "open", "row": inc})
                summary["incidents_created"] += 1
            for t in cand["correlated_faults"]:
                if t in fault_rows:
                    fault_rows[t].incident_id = inc.id
                    fault_rows[t].probable_root_cause = cand["description"]
                    fault_rows[t].ruled_out_json = cand["ruled_out"]
                    fault_rows[t].recommendation = "; ".join(cand["checklist"])
    db.flush()
    return summary
