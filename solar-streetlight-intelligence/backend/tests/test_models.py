from datetime import datetime, timezone
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from app.database.base import Base
from app.models import ALL_TABLES, Streetlight, SensorReading, WorkOrder

EXPECTED = {"streetlights", "hardware_components", "device_identifiers", "sensor_readings",
            "weather_irradiance", "energy_records", "diagnostic_rules", "incidents", "fault_events",
            "work_orders", "firmware_versions", "device_communications", "ml_models",
            "analysis_results", "audit_logs", "system_settings"}


def _pole(db):
    p = Streetlight(uid="P1", display_name="Pole 1", zone_name="A", panel_rated_w=20,
                    battery_chemistry="lead_acid", battery_nominal_v=12, battery_nominal_ah=7, led_rated_w=5)
    db.add(p); db.commit(); return p


def _reading(pid, seq=1, source="virtual_twin"):
    return SensorReading(streetlight_id=pid, boot_id="b1", sequence_no=seq, data_source=source,
                         recorded_at=datetime.now(timezone.utc))


def test_exactly_sixteen_tables():
    assert len(ALL_TABLES) == 16
    assert set(Base.metadata.tables) == EXPECTED


def test_wal_and_foreign_keys(db):
    assert db.execute(text("PRAGMA journal_mode")).scalar().lower() == "wal"
    assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_ingestion_key_is_unique(db):
    p = _pole(db)
    db.add(_reading(p.id)); db.commit()
    db.add(_reading(p.id)); 
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(_reading(p.id, source="csv_import")); db.commit()  # different source is allowed


def test_invalid_data_source_rejected(db):
    p = _pole(db)
    db.add(_reading(p.id, source="made_up"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_work_order_close_requires_outcome(db):
    p = _pole(db)
    db.add(WorkOrder(streetlight_id=p.id, title="x", status="verified_closed"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_savepoint_release_does_not_commit_the_outer_transaction(db, factory):
    """Regression for pysqlite's SAVEPOINT quirk: data inside a released savepoint must still roll back with the outer transaction."""
    db.add(Streetlight(uid="SP1", display_name="x", zone_name="z", panel_rated_w=20, battery_chemistry="lead_acid",
                       battery_nominal_v=12, battery_nominal_ah=7, led_rated_w=5))
    with db.begin_nested():
        db.flush()
    db.rollback()
    with factory() as other:
        assert other.execute(text("select count(*) from streetlights")).scalar() == 0
