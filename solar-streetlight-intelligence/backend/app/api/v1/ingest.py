import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import state
from app.api.v1.deps import device_auth
from app.config import settings
from app.core.security import check_request_signature
from app.database.session import get_db
from app.models import Streetlight
from app.schemas.device import IngestBatch
from app.services.ingestion import ingest_readings

router = APIRouter(tags=["ingest"])
MAX_BODY_BYTES = 512 * 1024


async def raw_body(request: Request) -> bytes:
    """Read the body with a hard size cap (also for chunked uploads) before any parsing."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise HTTPException(413, "request body too large")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise HTTPException(413, "request body too large")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/ingest/readings")
def ingest(request: Request, raw: bytes = Depends(raw_body), sl: Streetlight = Depends(device_auth),
           db: Session = Depends(get_db)):
    """Authenticated device endpoint. data_source is ALWAYS live_esp32; clients cannot choose it.
    Deliberately a plain `def`: the database work runs in the threadpool and cannot stall the event loop (SSE, heartbeats).
    If X-SSI-Timestamp/X-SSI-Signature are sent they must verify (mandatory when SSI_REQUIRE_SIGNATURE=true)."""
    ok, reason = check_request_signature(sl.api_key_hash, request.headers.get("x-ssi-timestamp"),
                                         request.headers.get("x-ssi-signature"), raw, time.time(), settings.require_signature)
    if not ok:
        raise HTTPException(401, reason)
    try:
        body = IngestBatch.model_validate_json(raw)
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False, include_input=False))
    if len(body.readings) > settings.max_batch_size:
        raise HTTPException(413, f"batch larger than {settings.max_batch_size} readings")
    res = ingest_readings(db, sl, [r.model_dump() for r in body.readings], "live_esp32")
    db.commit()
    flags = {x["sequence_no"]: x.get("quality_flag", "valid") for x in res["results"]}
    for r in res["accepted_readings"]:
        state.hub.publish("reading", {
            "uid": sl.uid, "data_source": "live_esp32", "recorded_at": r["recorded_at"].isoformat(),
            "sequence_no": r["sequence_no"], "solar_w": r["solar_w"], "battery_v": r["battery_v"],
            "led_w": r["led_w"], "led_pwm_pct": r["led_pwm_pct"], "led_state": r["led_state"],
            "temp_c": r["temp_c"], "quality_flag": flags.get(r["sequence_no"], "valid")}, "live_esp32")
    return {k: res[k] for k in ("accepted", "duplicates", "rejected", "results")} | {"data_source": "live_esp32"}
