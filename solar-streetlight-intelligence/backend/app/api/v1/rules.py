from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import check_source, require_admin
from app.core.audit import record_audit
from app.database.base import utcnow
from app.database.session import get_db
from app.diagnostics.context import add_peer_residuals, build_contexts
from app.dsl import compile_rule, validate_source
from app.dsl.backtest import backtest
from app.models import AuditLog, DiagnosticRule, Streetlight
from app.services.diagnostics_service import ensure_seed_rules, load_readings, profile_of

router = APIRouter(tags=["rules"])


class Source(BaseModel):
    source: str = Field(max_length=2000)


class RuleIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    source: str = Field(max_length=2000)


class RuleTest(BaseModel):
    source: str = Field(max_length=2000)
    uid: str
    data_source: str
    hours: int = Field(default=24, ge=1, le=24 * 30)
    expected_windows: list[tuple[float, float]] | None = None


class Enabled(BaseModel):
    enabled: bool


def _out(r: DiagnosticRule) -> dict:
    return {"id": r.id, "name": r.name, "source": r.dsl_expression, "fault_type": r.fault_type, "severity": r.severity,
            "persistence_sec": r.persistence_sec, "enabled": r.is_enabled, "version": r.version,
            "updated_at": r.updated_at.isoformat() + "Z" if r.updated_at else None}


@router.post("/rules/validate")
def validate(body: Source):
    return validate_source(body.source)


@router.post("/rules/test")
def dry_run(body: RuleTest, db: Session = Depends(get_db)):
    """Dry-run over historical telemetry. Writes nothing."""
    check_source(body.data_source)
    c = compile_rule(body.source)
    if not c.valid:
        raise HTTPException(422, {"errors": [e.to_dict() for e in c.errors]})
    since = utcnow() - timedelta(hours=body.hours)
    ctx, target = {}, None
    for sl in db.execute(select(Streetlight)).scalars():
        rs = load_readings(db, sl, body.data_source, since)
        if rs:
            ctx[sl.uid] = build_contexts(rs, profile_of(sl))
    if body.uid not in ctx:
        raise HTTPException(404, "no telemetry for that device and source in the window")
    add_peer_residuals(ctx)
    res = backtest(c.rule, ctx[body.uid], body.expected_windows, clear_after_sec=600)
    return res | {"uid": body.uid, "data_source": body.data_source, "window_hours": body.hours,
                  "dry_run": True, "incidents_created": 0}


@router.get("/rules")
def list_rules(db: Session = Depends(get_db)):
    ensure_seed_rules(db); db.commit()
    return [_out(r) for r in db.execute(select(DiagnosticRule).order_by(DiagnosticRule.id)).scalars()]


@router.post("/rules", status_code=201, dependencies=[Depends(require_admin)])
def create_rule(body: RuleIn, db: Session = Depends(get_db)):
    c = compile_rule(body.source)
    if not c.valid:
        raise HTTPException(422, {"errors": [e.to_dict() for e in c.errors]})
    if db.execute(select(DiagnosticRule).where(DiagnosticRule.name == body.name)).scalar_one_or_none():
        raise HTTPException(409, "rule name exists")
    r = DiagnosticRule(name=body.name, dsl_expression=body.source, fault_type=c.rule.fault_type, severity=c.rule.severity,
                       persistence_sec=int(c.rule.for_sec), is_enabled=True, version=1)
    db.add(r); db.flush()
    record_audit(db, "admin", "rule.create", "rule", str(r.id), {"source": body.source, "version": 1})
    db.commit()
    return _out(r)


@router.put("/rules/{rule_id}", dependencies=[Depends(require_admin)])
def update_rule(rule_id: int, body: RuleIn, db: Session = Depends(get_db)):
    r = db.get(DiagnosticRule, rule_id)
    if r is None:
        raise HTTPException(404, "rule not found")
    c = compile_rule(body.source)
    if not c.valid:
        raise HTTPException(422, {"errors": [e.to_dict() for e in c.errors]})
    old = {"source": r.dsl_expression, "version": r.version, "name": r.name}
    r.name, r.dsl_expression, r.fault_type, r.severity = body.name, body.source, c.rule.fault_type, c.rule.severity
    r.persistence_sec, r.version = int(c.rule.for_sec), r.version + 1
    record_audit(db, "admin", "rule.update", "rule", str(r.id), {"previous": old, "source": body.source, "version": r.version})
    db.commit()
    return _out(r)


@router.patch("/rules/{rule_id}/enabled", dependencies=[Depends(require_admin)])
def set_enabled(rule_id: int, body: Enabled, db: Session = Depends(get_db)):
    r = db.get(DiagnosticRule, rule_id)
    if r is None:
        raise HTTPException(404, "rule not found")
    r.is_enabled = body.enabled
    record_audit(db, "admin", "rule.enable" if body.enabled else "rule.disable", "rule", str(r.id))
    db.commit()
    return _out(r)


@router.get("/rules/{rule_id}/history")
def history(rule_id: int, db: Session = Depends(get_db)):
    rows = db.execute(select(AuditLog).where(AuditLog.target_type == "rule", AuditLog.target_id == str(rule_id))
                      .order_by(AuditLog.id)).scalars().all()
    return [{"at": a.created_at.isoformat() + "Z", "action": a.action, "version": a.details_json.get("version"),
             "source": a.details_json.get("source"), "previous": a.details_json.get("previous")} for a in rows]
