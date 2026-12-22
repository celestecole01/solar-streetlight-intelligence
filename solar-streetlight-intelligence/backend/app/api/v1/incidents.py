from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import check_source, require_admin
from app.core.audit import record_audit
from app.database.base import utcnow
from app.database.session import get_db
from app.models import FaultEvent, Incident, Streetlight, WorkOrder
from app.services.diagnostics_service import run_diagnostics

router = APIRouter(tags=["incidents"])


def incident_out(db: Session, i: Incident, detail: bool = False) -> dict:
    sl = db.get(Streetlight, i.streetlight_id)
    out = {"id": i.id, "uid": sl.uid, "zone": sl.zone_name, "root_cause_type": i.root_cause_type, "probable": True,
           "severity": i.severity, "status": i.status, "summary": i.summary, "correlated_fault_count": i.correlated_fault_count,
           "verification_status": i.verification_status, "data_source": i.data_source,
           "opened_at": i.opened_at.isoformat() + "Z", "priority": i.priority_score}
    if detail:
        faults = db.execute(select(FaultEvent).where(FaultEvent.incident_id == i.id)).scalars().all()
        out |= {"evidence": i.evidence_json, "priority_breakdown": i.priority_breakdown_json,
                "linked_faults": [{"id": f.id, "fault_type": f.fault_type, "severity": f.severity, "rule": f.evidence_json.get("rule"),
                                   "condition": f.observed_condition, "detected_at": f.detected_at.isoformat() + "Z",
                                   "cleared": f.cleared_at is not None, "ruled_out": f.ruled_out_json} for f in faults],
                "work_order_ids": [w.id for w in db.execute(select(WorkOrder).where(WorkOrder.incident_id == i.id)).scalars()]}
    return out


@router.post("/diagnostics/run", dependencies=[Depends(require_admin)])
def run(data_source: str = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    res = run_diagnostics(db, data_source)
    db.commit()
    return res


@router.get("/incidents")
def list_incidents(data_source: str = Query(...), status: str | None = None, db: Session = Depends(get_db)):
    check_source(data_source)
    q = select(Incident).where(Incident.data_source == data_source).order_by(Incident.opened_at.desc())
    if status:
        q = q.where(Incident.status == status)
    return [incident_out(db, i) for i in db.execute(q).scalars()]


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: int, db: Session = Depends(get_db)):
    i = db.get(Incident, incident_id)
    if i is None:
        raise HTTPException(404, "incident not found")
    return incident_out(db, i, detail=True)


@router.post("/incidents/{incident_id}/acknowledge", dependencies=[Depends(require_admin)])
def acknowledge(incident_id: int, db: Session = Depends(get_db)):
    i = db.get(Incident, incident_id)
    if i is None:
        raise HTTPException(404, "incident not found")
    if i.status != "open":
        raise HTTPException(409, f"incident is {i.status}")
    i.status, i.acknowledged_at = "acknowledged", utcnow().replace(tzinfo=None)
    record_audit(db, "admin", "incident.acknowledge", "incident", str(i.id))
    db.commit()
    return incident_out(db, i)
