from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import require_admin
from app.core.audit import record_audit
from app.database.session import get_db
from app.models import Streetlight
from app.services.csv_import import parse_csv
from app.services.ingestion import ingest_readings

router = APIRouter(tags=["import"])
MAX_CSV_BYTES = 25 * 1024 * 1024


def _import(db: Session, data: bytes, default_uid: str | None, filename: str | None) -> dict:
    try:
        parsed = parse_csv(data.decode("utf-8-sig"), default_uid=default_uid)
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must be UTF-8")
    if parsed.row_count == 0:
        raise HTTPException(422, {"message": "no importable rows", "errors": parsed.errors[:20]})
    summary = {}
    for uid, rows in parsed.rows.items():
        sl = db.execute(select(Streetlight).where(Streetlight.uid == uid)).scalar_one_or_none()
        if sl is None:
            summary[uid] = {"status": "skipped", "reason": "device not registered; create it first"}
            continue
        res = ingest_readings(db, sl, rows, parsed.source)
        summary[uid] = {k: res[k] for k in ("accepted", "duplicates", "rejected")}
    record_audit(db, "admin", "import.csv", "file", filename, {"source": parsed.source, "rows": parsed.row_count})
    db.commit()
    return {"data_source": parsed.source, "rows_parsed": parsed.row_count, "row_errors": parsed.errors[:20], "devices": summary}


@router.post("/import/csv", dependencies=[Depends(require_admin)])
async def import_csv(file: UploadFile = File(...), default_uid: str | None = None, db: Session = Depends(get_db)):
    data = await file.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise HTTPException(413, "CSV larger than 25 MB")
    return await run_in_threadpool(_import, db, data, default_uid, file.filename)     # heavy work off the event loop
