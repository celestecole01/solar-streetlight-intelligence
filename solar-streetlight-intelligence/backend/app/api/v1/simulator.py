from fastapi import APIRouter, Depends, HTTPException

from app import state
from app.api.v1.deps import require_admin
from app.schemas.device import FaultIn, SimStart
from app.simulator.engine import FAULT_TYPES

router = APIRouter(prefix="/simulator", tags=["simulator"], dependencies=[Depends(require_admin)])


def _runner():
    if state.runner is None:
        raise HTTPException(503, "simulator not initialised")
    return state.runner


@router.get("/status")
def status():
    return _runner().status()


@router.post("/start")
def start(body: SimStart):
    r = _runner()
    try:
        with r.session_factory() as db:
            r.ensure_devices(db)
            db.commit()
        r.start(body.speed)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return r.status()


@router.post("/stop")
async def stop():
    await _runner().stop()
    return _runner().status()


@router.post("/speed")
def speed(body: SimStart):
    try:
        _runner().set_speed(body.speed)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return _runner().status()


@router.post("/faults")
def inject(body: FaultIn):
    r = _runner()
    r._ensure_fleet()
    try:
        r.fleet.inject_fault(body.uid, body.fault_type, body.severity, body.start_in_s, body.duration_s)
    except KeyError:
        raise HTTPException(404, "unknown twin device")
    except ValueError as e:
        raise HTTPException(422, f"{e}; valid types: {list(FAULT_TYPES)}")
    return r.status()


@router.delete("/faults")
def clear(uid: str | None = None, fault_type: str | None = None):
    r = _runner()
    r._ensure_fleet()
    return {"cleared": r.fleet.clear_faults(uid, fault_type)}
