"""Idempotent ingestion into SQLite. DB code: requires SQLAlchemy.

Duplicate key = (streetlight_id, boot_id, sequence_no, data_source). Duplicates are reported, never
re-inserted, never errors. Quality problems are stored with a flag (not dropped) so they remain auditable;
energy analytics exclude sensor_fault/stale/suspect points.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.models import DeviceCommunication, SensorReading, Streetlight
from app.schemas.enums import DataSource
from app.services.quality import sequence_gaps, validate_reading
from app.services.readings import NUMERIC, normalize_reading

CHUNK = 1000


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None)      # SQLite stores naive UTC


def _comm(db: Session, sl: Streetlight) -> DeviceCommunication:
    c = db.execute(select(DeviceCommunication).where(DeviceCommunication.streetlight_id == sl.id)).scalar_one_or_none()
    if c is None:
        c = DeviceCommunication(streetlight_id=sl.id, packets_received=0, packets_duplicate=0, packets_dropped=0)
        db.add(c)
        db.flush()
    return c


def _existing_keys(db: Session, sl_id: int, source: str, rows: list[dict]) -> set[tuple[str, int]]:
    keys: set[tuple[str, int]] = set()
    by_boot: dict[str, list[int]] = {}
    for r in rows:
        by_boot.setdefault(r["boot_id"], []).append(r["sequence_no"])
    for boot, seqs in by_boot.items():
        q = select(SensorReading.boot_id, SensorReading.sequence_no).where(
            SensorReading.streetlight_id == sl_id, SensorReading.data_source == source,
            SensorReading.boot_id == boot, SensorReading.sequence_no.between(min(seqs), max(seqs)))
        keys.update((b, s) for b, s in db.execute(q))
    return keys


def ingest_readings(db: Session, sl: Streetlight, raw_readings: list[dict], data_source: str,
                    now: datetime | None = None, max_future_sec: int = 300) -> dict:
    if data_source not in {e.value for e in DataSource}:
        raise ValueError(f"invalid data_source {data_source!r}")
    live = data_source == DataSource.live_esp32.value
    now = now or utcnow()
    now_epoch = now.timestamp()
    results: list[dict] = [{} for _ in raw_readings]
    prepared: list[tuple[int, dict]] = []

    for i, raw in enumerate(raw_readings):
        try:
            r = normalize_reading(raw)
        except (ValueError, TypeError) as e:
            results[i] = {"index": i, "sequence_no": raw.get("sequence_no"), "status": "rejected", "reasons": [str(e)]}
            continue
        if live and r["t"] > now_epoch + max_future_sec:
            results[i] = {"index": i, "sequence_no": r["sequence_no"], "status": "rejected",
                          "reasons": ["recorded_at is in the future"]}
            continue
        prepared.append((i, r))

    existing = _existing_keys(db, sl.id, data_source, [r for _, r in prepared])
    prev = None
    if live:
        last = db.execute(select(SensorReading).where(SensorReading.streetlight_id == sl.id,
                          SensorReading.data_source == data_source).order_by(SensorReading.recorded_at.desc()).limit(1)
                          ).scalar_one_or_none()
        if last:
            prev = {"t": last.recorded_at.replace(tzinfo=timezone.utc).timestamp(), "battery_v": last.battery_v}

    to_insert: list[tuple[int, dict, dict]] = []
    seen = set(existing)
    dup = 0
    for i, r in prepared:
        key = (r["boot_id"], r["sequence_no"])
        if key in seen:
            dup += 1
            results[i] = {"index": i, "sequence_no": r["sequence_no"], "status": "duplicate", "reasons": []}
            continue
        seen.add(key)
        q = validate_reading(r, prev, ingested_at=now_epoch if live else None)
        prev = r
        row = {k: r[k] for k in NUMERIC} | {
            "streetlight_id": sl.id, "boot_id": r["boot_id"], "sequence_no": r["sequence_no"],
            "recorded_at": _naive_utc(r["recorded_at"]), "ingested_at": _naive_utc(now),
            "led_state": r["led_state"], "rssi_dbm": r["rssi_dbm"], "quality_flag": q.flag,
            "sensor_health_json": {"reasons": q.reasons}, "data_source": data_source,
            "verification_status": "unavailable"}
        to_insert.append((i, r, row))
        results[i] = {"index": i, "sequence_no": r["sequence_no"], "status": "accepted",
                      "quality_flag": q.flag, "reasons": q.reasons}

    for start in range(0, len(to_insert), CHUNK):
        chunk = to_insert[start:start + CHUNK]
        try:
            with db.begin_nested():
                db.execute(insert(SensorReading), [row for _, _, row in chunk])
        except IntegrityError:                       # concurrent writer inserted a key: fall back per row
            for i, r, row in chunk:
                try:
                    with db.begin_nested():
                        db.execute(insert(SensorReading), [row])
                except IntegrityError:
                    results[i] = {"index": i, "sequence_no": r["sequence_no"], "status": "duplicate", "reasons": []}
                    dup += 1

    accepted = [(i, r) for i, r, _ in to_insert if results[i]["status"] == "accepted"]
    comm = _comm(db, sl)
    comm.packets_received = (comm.packets_received or 0) + len(accepted)
    comm.packets_duplicate = (comm.packets_duplicate or 0) + dup
    if accepted:
        by_boot: dict[str, list[int]] = {}
        for _, r in accepted:
            by_boot.setdefault(r["boot_id"], []).append(r["sequence_no"])
        dropped = sum(b - a - 1 for seqs in by_boot.values() for a, b in sequence_gaps(seqs))
        for boot, seqs in by_boot.items():
            if comm.last_boot_id == boot and comm.last_sequence_no is not None and min(seqs) > comm.last_sequence_no + 1:
                dropped += min(seqs) - comm.last_sequence_no - 1
        comm.packets_dropped = (comm.packets_dropped or 0) + dropped
        prior_boot, prior_seq = comm.last_boot_id, comm.last_sequence_no
        last_boot = accepted[-1][1]["boot_id"]
        newest = max(by_boot[last_boot])
        comm.last_sequence_no = max(prior_seq, newest) if (prior_boot == last_boot and prior_seq is not None) else newest
        comm.last_boot_id = last_boot
        comm.last_seen_at = _naive_utc(now)
        comm.connection_state = "online"
    db.flush()

    rejected = sum(1 for r in results if r["status"] == "rejected")
    return {"accepted": len(accepted), "duplicates": dup, "rejected": rejected, "results": results,
            "accepted_readings": [r for _, r in accepted], "data_source": data_source}
