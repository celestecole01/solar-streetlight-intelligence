from fastapi import APIRouter
from . import analytics, devices, energy, fleet, ingest, imports, incidents, lab, rules, simulator, stream, telemetry, weather, workorders

router = APIRouter()
for m in (devices, ingest, telemetry, stream, imports, simulator, energy, fleet, rules, incidents, workorders, analytics, lab, weather):
    router.include_router(m.router)
