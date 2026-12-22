import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import check_source, require_admin
from app.config import settings
from app.core.audit import record_audit
from app.database.session import get_db
from app.models import EnergyRecord, FirmwareVersion, Incident, Streetlight, WorkOrder
from app.reports.fleet import build_fleet_csv, build_fleet_pdf
from app.services import analytics_service as svc
from app.services import firmware as fw
from app.services.backup import backup_database, verify_backup

router = APIRouter(tags=["lab"])


# ---- firmware (read-only analysis of uploaded files) ----
def _store_firmware(db: Session, data: bytes, filename: str | None) -> dict:
    info = fw.analyze(data, filename or "")
    dest_dir = Path(settings.data_dir) / "firmware"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex}.bin"                    # server-generated name: no path traversal
    dest.write_bytes(data)
    d = info["details"] or {}
    row = FirmwareVersion(version_tag=(d.get("app_desc") or {}).get("version") or (info["version_strings"][0] if info["version_strings"] else None),
                          original_filename=(filename or "upload")[:255], stored_path=str(dest), sha256=info["sha256"],
                          image_format=info["format"], architecture=d.get("machine") or d.get("chip"), file_size_bytes=len(data),
                          entropy_summary_json=info["entropy"], extracted_components_json={"details": info["details"],
                          "version_strings": info["version_strings"]}, data_source="csv_import", verification_status="unavailable")
    db.add(row); db.flush()
    record_audit(db, "admin", "firmware.upload", "firmware", str(row.id), {"sha256": row.sha256})
    db.commit()
    return {"id": row.id, "sha256": row.sha256, "format": row.image_format, "architecture": row.architecture,
            "analysis": info, "note": "Static read-only analysis; the file was not executed or flashed."}


@router.post("/firmware/upload", dependencies=[Depends(require_admin)])
async def upload(file: UploadFile = File(...), db: Session = Depends(get_db)):
    limit = settings.max_firmware_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"file larger than {settings.max_firmware_upload_mb} MB")
    if not data:
        raise HTTPException(422, "empty file")
    return await run_in_threadpool(_store_firmware, db, data, file.filename)


@router.get("/firmware")
def list_fw(db: Session = Depends(get_db)):
    return [{"id": f.id, "filename": f.original_filename, "sha256": f.sha256, "format": f.image_format,
             "architecture": f.architecture, "version": f.version_tag, "size": f.file_size_bytes,
             "created_at": f.created_at.isoformat() + "Z"} for f in db.execute(select(FirmwareVersion).order_by(FirmwareVersion.id.desc())).scalars()]


class Cmp(BaseModel):
    a: int
    b: int


@router.post("/firmware/compare")
def compare(body: Cmp, db: Session = Depends(get_db)):
    a, b = db.get(FirmwareVersion, body.a), db.get(FirmwareVersion, body.b)
    if a is None or b is None:
        raise HTTPException(404, "firmware not found")
    return fw.compare(Path(a.stored_path).read_bytes(), Path(b.stored_path).read_bytes())


# ---- reports ----
def _report_data(db: Session, data_source: str) -> dict:
    poles = []
    for sl in db.execute(select(Streetlight).order_by(Streetlight.uid)).scalars():
        r = db.execute(select(EnergyRecord).where(EnergyRecord.streetlight_id == sl.id, EnergyRecord.data_source == data_source)
                       .order_by(EnergyRecord.bucket_date.desc()).limit(1)).scalar_one_or_none()
        if r:
            poles.append({"uid": sl.uid, "zone": sl.zone_name, "generated_wh": r.generated_wh, "consumed_wh": r.consumed_wh,
                          "net_wh": r.net_balance_wh, "coverage_pct": r.data_coverage_pct, "data_source": r.data_source})
    incs = [{"id": i.id, "uid": db.get(Streetlight, i.streetlight_id).uid, "root_cause_type": i.root_cause_type, "severity": i.severity,
             "status": i.status, "verification_status": i.verification_status, "priority": i.priority_score}
            for i in db.execute(select(Incident).where(Incident.data_source == data_source).order_by(Incident.id.desc()).limit(50)).scalars()]
    now = datetime.now(timezone.utc)
    return {"data_source": data_source, "generated_at": now.strftime("%Y-%m-%d %H:%M UTC"), "period": "latest daily bucket per pole",
            "poles": poles, "incidents": incs, "kpis": svc.kpis(db, data_source)}


@router.get("/reports/fleet.pdf")
def pdf(data_source: str = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    return Response(build_fleet_pdf(_report_data(db, data_source)), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="ssi-fleet-{data_source}.pdf"'})


@router.get("/reports/fleet.csv")
def csv_report(data_source: str = Query(...), db: Session = Depends(get_db)):
    check_source(data_source)
    return Response(build_fleet_csv(_report_data(db, data_source)), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="ssi-fleet-{data_source}.csv"'})


# ---- backup ----
def _db_file() -> Path:
    url = settings.database_url
    if not url.startswith("sqlite:///"):
        raise HTTPException(501, "backup supports SQLite only")
    return Path(url.replace("sqlite:///", "", 1))


@router.post("/system/backup", dependencies=[Depends(require_admin)])
def backup(db: Session = Depends(get_db)):
    res = backup_database(_db_file(), Path(settings.data_dir) / "backups")
    record_audit(db, "admin", "system.backup", "database", Path(res["path"]).name, {"verified": res["verified"], "sha256": res["sha256"]})
    db.commit()
    if not res["verified"]:
        raise HTTPException(500, {"message": "backup written but failed verification", **res})
    return res


@router.get("/system/backups")
def backups():
    d = Path(settings.data_dir) / "backups"
    return [{"name": p.name, "size_bytes": p.stat().st_size} for p in sorted(d.glob("ssi-backup-*.db"), reverse=True)] if d.exists() else []


@router.post("/system/backups/{name}/verify", dependencies=[Depends(require_admin)])
def verify(name: str):
    p = Path(settings.data_dir) / "backups" / name
    if "/" in name or "\\" in name or not name.startswith("ssi-backup-") or not p.is_file():
        raise HTTPException(404, "backup not found")
    return verify_backup(p)
