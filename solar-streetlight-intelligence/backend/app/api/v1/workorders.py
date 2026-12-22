from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.core.audit import record_audit
from app.database.base import utcnow
from app.database.session import get_db
from app.models import Incident, Streetlight, WorkOrder
from app.services.workorders import OUTCOMES, check_transition, close_check, incident_effect

router = APIRouter(tags=["work-orders"], dependencies=[Depends(require_admin)])


class Create(BaseModel):
    incident_id: int
    title: str | None = Field(default=None, max_length=200)


class Assign(BaseModel):
    technician: str = Field(min_length=2, max_length=80)


class Status(BaseModel):
    status: str


class Note(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class Part(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: int = Field(default=1, ge=1, le=1000)


class Close(BaseModel):
    outcome: str
    notes: str = Field(min_length=1, max_length=2000)
    estimated_wh_recovered: float | None = Field(default=None, ge=0, le=100000)


def _wo(w: WorkOrder, uid: str) -> dict:
    iso = lambda d: d.isoformat() + "Z" if d else None
    return {"id": w.id, "incident_id": w.incident_id, "uid": uid, "title": w.title, "status": w.status,
            "assigned_to": w.assigned_to, "priority": w.priority_score, "checklist": w.checklist_json,
            "notes": w.notes_json, "parts_used": w.parts_used_json, "technician_outcome": w.technician_outcome,
            "resolution_notes": w.resolution_notes, "estimated_wh_recovered": w.estimated_wh_recovered,
            "estimated_wh_is_estimate": True, "evidence": w.evidence_json,
            "created_at": iso(w.created_at), "started_at": iso(w.started_at), "closed_at": iso(w.closed_at)}


def _get(db, wid) -> tuple[WorkOrder, Streetlight]:
    w = db.get(WorkOrder, wid)
    if w is None:
        raise HTTPException(404, "work order not found")
    return w, db.get(Streetlight, w.streetlight_id)


@router.post("/work-orders", status_code=201)
def create(body: Create, db: Session = Depends(get_db)):
    inc = db.get(Incident, body.incident_id)
    if inc is None:
        raise HTTPException(404, "incident not found")
    if inc.status == "resolved":
        raise HTTPException(409, "incident already resolved")
    open_wo = db.execute(select(WorkOrder).where(WorkOrder.incident_id == inc.id, WorkOrder.status != "verified_closed")).scalar_one_or_none()
    if open_wo:
        raise HTTPException(409, f"work order {open_wo.id} is already open for this incident")
    sl = db.get(Streetlight, inc.streetlight_id)
    w = WorkOrder(incident_id=inc.id, streetlight_id=sl.id, title=body.title or f"Inspect {sl.uid}: probable {inc.root_cause_type}",
                  priority_score=inc.priority_score, status="open", checklist_json=(inc.evidence_json or {}).get("checklist", []),
                  evidence_json={"incident_id": inc.id, "root_cause_type": inc.root_cause_type, "verification_status": inc.verification_status,
                                 "faults": (inc.evidence_json or {}).get("faults", [])})
    db.add(w); db.flush()
    record_audit(db, "admin", "workorder.create", "work_order", str(w.id), {"incident_id": inc.id})
    db.commit()
    return _wo(w, sl.uid)


@router.get("/work-orders")
def list_wo(status: str | None = None, db: Session = Depends(get_db)):
    q = select(WorkOrder).order_by(WorkOrder.id.desc())
    if status:
        q = q.where(WorkOrder.status == status)
    return [_wo(w, db.get(Streetlight, w.streetlight_id).uid) for w in db.execute(q).scalars()]


@router.patch("/work-orders/{wid}/assign")
def assign(wid: int, body: Assign, db: Session = Depends(get_db)):
    w, sl = _get(db, wid)
    if w.status == "verified_closed":
        raise HTTPException(409, "work order is closed")
    w.assigned_to = body.technician
    if w.status == "open":
        w.status = "assigned"
    record_audit(db, "admin", "workorder.assign", "work_order", str(w.id), {"technician": body.technician})
    db.commit()
    return _wo(w, sl.uid)


@router.post("/work-orders/{wid}/status")
def set_status(wid: int, body: Status, db: Session = Depends(get_db)):
    w, sl = _get(db, wid)
    err = check_transition(w.status, body.status, w.assigned_to)
    if err:
        raise HTTPException(409, err)
    if body.status == "in_progress" and w.started_at is None:
        w.started_at = utcnow().replace(tzinfo=None)
    w.status = body.status
    record_audit(db, "admin", "workorder.status", "work_order", str(w.id), {"status": body.status})
    db.commit()
    return _wo(w, sl.uid)


@router.post("/work-orders/{wid}/notes")
def add_note(wid: int, body: Note, db: Session = Depends(get_db)):
    w, sl = _get(db, wid)
    w.notes_json = [*(w.notes_json or []), {"at": utcnow().isoformat(), "by": w.assigned_to or "admin", "text": body.text}]
    db.commit()
    return _wo(w, sl.uid)


@router.post("/work-orders/{wid}/parts")
def add_part(wid: int, body: Part, db: Session = Depends(get_db)):
    w, sl = _get(db, wid)
    w.parts_used_json = [*(w.parts_used_json or []), {"name": body.name, "quantity": body.quantity}]
    db.commit()
    return _wo(w, sl.uid)


@router.post("/work-orders/{wid}/close")
def close(wid: int, body: Close, db: Session = Depends(get_db)):
    w, sl = _get(db, wid)
    err = close_check(w.status, True, body.outcome, body.notes)
    if err:
        raise HTTPException(409 if "must be in_progress" in err or "already" in err else 422, err)
    now = utcnow().replace(tzinfo=None)
    w.status, w.technician_outcome, w.resolution_notes, w.closed_at = "verified_closed", body.outcome, body.notes, now
    w.estimated_wh_recovered = body.estimated_wh_recovered
    if w.incident_id:
        inc = db.get(Incident, w.incident_id)
        eff = incident_effect(body.outcome)
        inc.status, inc.verification_status, inc.resolved_at = eff["status"], eff["verification_status"], now
    record_audit(db, "admin", "workorder.close", "work_order", str(w.id), {"outcome": body.outcome})
    db.commit()
    return _wo(w, sl.uid)
