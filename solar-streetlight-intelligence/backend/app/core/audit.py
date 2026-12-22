"""Tamper-evident audit log: each row stores prev_hash and hash inside details_json."""
import hashlib
import json

GENESIS = "0" * 64


def compute_hash(prev_hash: str, actor: str, action: str, target_type: str | None,
                 target_id: str | None, details: dict, created_iso: str) -> str:
    payload = json.dumps([prev_hash, actor, action, target_type, target_id, details, created_iso],
                         sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def record_audit(db, actor: str, action: str, target_type: str | None = None,
                 target_id: str | None = None, details: dict | None = None):
    from sqlalchemy import select
    from app.database.base import utcnow
    from app.models import AuditLog
    details = dict(details or {})
    last = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).scalar_one_or_none()
    prev = (last.details_json or {}).get("_hash", GENESIS) if last else GENESIS
    now = utcnow().replace(microsecond=0)
    h = compute_hash(prev, actor, action, target_type, target_id, details, now.isoformat())
    row = AuditLog(actor=actor, action=action, target_type=target_type, target_id=target_id,
                   details_json={**details, "_prev_hash": prev, "_hash": h}, created_at=now)
    db.add(row)
    db.flush()
    return row


def verify_chain(db) -> dict:
    from sqlalchemy import select
    from app.models import AuditLog
    prev = GENESIS
    for row in db.execute(select(AuditLog).order_by(AuditLog.id)).scalars():
        d = dict(row.details_json or {})
        stored_prev, stored_hash = d.pop("_prev_hash", None), d.pop("_hash", None)
        created = row.created_at.replace(tzinfo=None).isoformat() if row.created_at else ""
        # created_at round-trips through SQLite without tz; compare on the naive UTC form
        ok = stored_prev == prev and stored_hash in {
            compute_hash(prev, row.actor, row.action, row.target_type, row.target_id, d, created),
            compute_hash(prev, row.actor, row.action, row.target_type, row.target_id, d, created + "+00:00")}
        if not ok:
            return {"valid": False, "broken_at_id": row.id}
        prev = stored_hash
    return {"valid": True, "broken_at_id": None}
