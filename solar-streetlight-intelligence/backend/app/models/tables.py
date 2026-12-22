"""The sixteen core tables (spec Part 6). UTC timestamps, provenance on every analytic record."""
from datetime import datetime
from typing import Any
from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index,
                        Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column
from app.database.base import Base, utcnow
from app.schemas.enums import (DataSource, IncidentStatus, QualityFlag, Severity,
                               TechnicianOutcome, VerificationStatus, WorkOrderStatus, values)


def _in(col: str, enum_cls, nullable: bool = False) -> str:
    vals = ",".join(f"'{v}'" for v in values(enum_cls))
    return f"{col} IN ({vals})" if not nullable else f"{col} IS NULL OR {col} IN ({vals})"


def ts(**kw):
    return mapped_column(DateTime(timezone=True), **kw)


class Streetlight(Base):
    __tablename__ = "streetlights"
    __table_args__ = (CheckConstraint("criticality_score BETWEEN 0 AND 10", name="criticality_range"),
                      CheckConstraint("status IN ('active','maintenance','offline','decommissioned')", name="status_enum"))
    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    zone_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    map_x: Mapped[float | None] = mapped_column(Float)
    map_y: Mapped[float | None] = mapped_column(Float)
    criticality_score: Mapped[float] = mapped_column(Float, default=5.0)
    panel_rated_w: Mapped[float] = mapped_column(Float, nullable=False)
    battery_chemistry: Mapped[str] = mapped_column(String(32), nullable=False)
    battery_nominal_v: Mapped[float] = mapped_column(Float, nullable=False)
    battery_nominal_ah: Mapped[float] = mapped_column(Float, nullable=False)
    led_rated_w: Mapped[float] = mapped_column(Float, nullable=False)
    controller_profile: Mapped[str | None] = mapped_column(String(64))
    api_key_hash: Mapped[str | None] = mapped_column(String(128))
    hmac_key_ref: Mapped[str | None] = mapped_column(String(128))  # reference only, never the key
    desired_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    reported_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    shadow_version: Mapped[int] = mapped_column(Integer, default=0)
    firmware_target_id: Mapped[int | None] = mapped_column(Integer)  # logical ref to firmware_versions.id (no FK: avoids circular dependency on SQLite)
    maintenance_until: Mapped[datetime | None] = ts()
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = ts(default=utcnow, nullable=False)


class HardwareComponent(Base):
    __tablename__ = "hardware_components"
    __table_args__ = (CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(String(80))
    model: Mapped[str | None] = mapped_column(String(80))
    version: Mapped[str | None] = mapped_column(String(40))
    specs_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source_module: Mapped[str | None] = mapped_column(String(60))
    acquisition_method: Mapped[str | None] = mapped_column(String(60))
    verification_status: Mapped[str] = mapped_column(String(20), default="unavailable")
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    limitations_json: Mapped[list[Any]] = mapped_column(JSON, default=list)


class DeviceIdentifier(Base):
    __tablename__ = "device_identifiers"
    __table_args__ = (UniqueConstraint("streetlight_id", "identifier_type", "normalized_value"),
                      CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"))
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), index=True)
    identifier_type: Mapped[str] = mapped_column(String(40), nullable=False)
    identifier_value: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(200), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), default="unavailable")
    verified_at: Mapped[datetime | None] = ts()


class SensorReading(Base):
    __tablename__ = "sensor_readings"
    __table_args__ = (
        UniqueConstraint("streetlight_id", "boot_id", "sequence_no", "data_source", name="uq_reading_ingestion_key"),
        Index("ix_readings_pole_time", "streetlight_id", "recorded_at"),
        Index("ix_readings_source_time", "data_source", "recorded_at"),
        CheckConstraint(_in("data_source", DataSource), name="data_source_enum"),
        CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"),
        CheckConstraint(_in("quality_flag", QualityFlag), name="quality_enum"),
        CheckConstraint("led_pwm_pct IS NULL OR led_pwm_pct BETWEEN 0 AND 100", name="pwm_range"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), nullable=False)
    boot_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    recorded_at: Mapped[datetime] = ts(nullable=False)
    ingested_at: Mapped[datetime] = ts(default=utcnow, nullable=False)
    solar_v: Mapped[float | None] = mapped_column(Float)
    solar_i: Mapped[float | None] = mapped_column(Float)
    solar_w: Mapped[float | None] = mapped_column(Float)
    battery_v: Mapped[float | None] = mapped_column(Float)
    led_i: Mapped[float | None] = mapped_column(Float)
    led_w: Mapped[float | None] = mapped_column(Float)
    led_pwm_pct: Mapped[float | None] = mapped_column(Float)
    led_state: Mapped[bool | None] = mapped_column(Boolean)
    temp_c: Mapped[float | None] = mapped_column(Float)
    ambient_lux: Mapped[float | None] = mapped_column(Float)
    rssi_dbm: Mapped[int | None] = mapped_column(Integer)
    sensor_health_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    quality_flag: Mapped[str] = mapped_column(String(20), default="valid")
    data_source: Mapped[str] = mapped_column(String(20), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), default="unavailable")


class WeatherIrradiance(Base):
    __tablename__ = "weather_irradiance"
    __table_args__ = (UniqueConstraint("zone_name", "recorded_hour_utc", "source"),
                      CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"))
    id: Mapped[int] = mapped_column(primary_key=True)
    zone_name: Mapped[str] = mapped_column(String(80), nullable=False)
    recorded_hour_utc: Mapped[datetime] = ts(nullable=False, index=True)
    ghi_wm2: Mapped[float | None] = mapped_column(Float)
    direct_radiation_wm2: Mapped[float | None] = mapped_column(Float)
    cloud_cover_pct: Mapped[float | None] = mapped_column(Float)
    ambient_temp_c: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    acquisition_method: Mapped[str | None] = mapped_column(String(60))
    verification_status: Mapped[str] = mapped_column(String(20), default="inferred")
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    limitations_json: Mapped[list[Any]] = mapped_column(JSON, default=list)


class EnergyRecord(Base):
    __tablename__ = "energy_records"
    __table_args__ = (UniqueConstraint("streetlight_id", "bucket_date", "data_source", "calculation_version"),
                      Index("ix_energy_pole_date", "streetlight_id", "bucket_date"),
                      CheckConstraint(_in("data_source", DataSource), name="data_source_enum"),
                      CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"),
                      CheckConstraint("data_coverage_pct IS NULL OR data_coverage_pct BETWEEN 0 AND 100", name="coverage_range"))
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), nullable=False)
    bucket_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    generated_wh: Mapped[float | None] = mapped_column(Float)
    expected_wh: Mapped[float | None] = mapped_column(Float)
    performance_ratio: Mapped[float | None] = mapped_column(Float)  # null unless irradiance+panel data suffice
    soiling_index: Mapped[float | None] = mapped_column(Float)
    consumed_wh: Mapped[float | None] = mapped_column(Float)
    net_balance_wh: Mapped[float | None] = mapped_column(Float)
    charge_hours: Mapped[float | None] = mapped_column(Float)
    runtime_hours: Mapped[float | None] = mapped_column(Float)
    peak_solar_w: Mapped[float | None] = mapped_column(Float)
    data_coverage_pct: Mapped[float | None] = mapped_column(Float)
    calculation_version: Mapped[str] = mapped_column(String(20), nullable=False)
    data_source: Mapped[str] = mapped_column(String(20), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), default="inferred")
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    limitations_json: Mapped[list[Any]] = mapped_column(JSON, default=list)


class DiagnosticRule(Base):
    __tablename__ = "diagnostic_rules"
    __table_args__ = (CheckConstraint(_in("severity", Severity), name="severity_enum"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    dsl_expression: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_ast_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # re-validated on load, never executed
    fault_type: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    persistence_sec: Mapped[int] = mapped_column(Integer, default=0)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = ts(default=utcnow, onupdate=utcnow)


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (Index("ix_incidents_pole_status", "streetlight_id", "status"),
                      CheckConstraint(_in("status", IncidentStatus), name="status_enum"),
                      CheckConstraint(_in("severity", Severity), name="severity_enum"),
                      CheckConstraint(_in("data_source", DataSource), name="data_source_enum"),
                      CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"),
                      CheckConstraint("priority_score IS NULL OR priority_score BETWEEN 0 AND 100", name="priority_range"))
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), nullable=False)
    root_cause_type: Mapped[str | None] = mapped_column(String(80))
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open")
    correlated_fault_count: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    priority_score: Mapped[float | None] = mapped_column(Float)
    priority_breakdown_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    data_source: Mapped[str] = mapped_column(String(20), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), default="inferred")  # probable until confirmed
    opened_at: Mapped[datetime] = ts(default=utcnow, nullable=False, index=True)
    acknowledged_at: Mapped[datetime | None] = ts()
    resolved_at: Mapped[datetime | None] = ts()


class FaultEvent(Base):
    __tablename__ = "fault_events"
    __table_args__ = (Index("ix_faults_pole_time", "streetlight_id", "detected_at"),
                      CheckConstraint(_in("severity", Severity), name="severity_enum"),
                      CheckConstraint(_in("data_source", DataSource), name="data_source_enum"),
                      CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"),
                      CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence_range"))
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), nullable=False)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("diagnostic_rules.id", ondelete="SET NULL"))
    fault_type: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    detection_method: Mapped[str] = mapped_column(String(40), nullable=False)
    observed_condition: Mapped[str | None] = mapped_column(Text)
    probable_root_cause: Mapped[str | None] = mapped_column(Text)
    ruled_out_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float)
    recommendation: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(20), default="inferred")
    data_source: Mapped[str] = mapped_column(String(20), nullable=False)
    detected_at: Mapped[datetime] = ts(nullable=False)
    cleared_at: Mapped[datetime | None] = ts()


class WorkOrder(Base):
    __tablename__ = "work_orders"
    __table_args__ = (CheckConstraint(_in("status", WorkOrderStatus), name="status_enum"),
                      CheckConstraint(_in("technician_outcome", TechnicianOutcome, True), name="outcome_enum"),
                      CheckConstraint("status != 'verified_closed' OR technician_outcome IS NOT NULL", name="close_requires_outcome"))
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    priority_score: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    checklist_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    technician_outcome: Mapped[str | None] = mapped_column(String(20))
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    estimated_wh_recovered: Mapped[float | None] = mapped_column(Float)  # estimate, never a measurement
    assigned_to: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime | None] = ts()
    parts_used_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    notes_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = ts(default=utcnow, nullable=False)
    closed_at: Mapped[datetime | None] = ts()


class FirmwareVersion(Base):
    __tablename__ = "firmware_versions"
    __table_args__ = (CheckConstraint(_in("data_source", DataSource), name="data_source_enum"),
                      CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"))
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int | None] = mapped_column(ForeignKey("streetlights.id", ondelete="SET NULL"), index=True)
    version_tag: Mapped[str | None] = mapped_column(String(60))
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)  # UUID-generated
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    image_format: Mapped[str | None] = mapped_column(String(10))
    architecture: Mapped[str | None] = mapped_column(String(40))
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    entropy_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    extracted_components_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_baseline: Mapped[bool] = mapped_column(Boolean, default=False)
    data_source: Mapped[str] = mapped_column(String(20), default="sample_fixture")
    verification_status: Mapped[str] = mapped_column(String(20), default="unavailable")
    created_at: Mapped[datetime] = ts(default=utcnow, nullable=False)


class DeviceCommunication(Base):
    __tablename__ = "device_communications"
    __table_args__ = (CheckConstraint("connection_state IN ('online','offline','degraded','unknown')", name="state_enum"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), unique=True)
    last_seen_at: Mapped[datetime | None] = ts()
    last_boot_id: Mapped[str | None] = mapped_column(String(64))
    last_sequence_no: Mapped[int | None] = mapped_column(Integer)
    packets_received: Mapped[int] = mapped_column(Integer, default=0)
    packets_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    packets_dropped: Mapped[int] = mapped_column(Integer, default=0)
    avg_latency_ms: Mapped[float | None] = mapped_column(Float)
    shadow_in_sync: Mapped[bool] = mapped_column(Boolean, default=False)
    connection_state: Mapped[str] = mapped_column(String(12), default="unknown")


class MLModel(Base):
    __tablename__ = "ml_models"
    __table_args__ = (CheckConstraint(_in("data_source", DataSource), name="data_source_enum"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(60), nullable=False)
    scope: Mapped[str] = mapped_column(String(40), default="fleet")
    dataset_origin: Mapped[str | None] = mapped_column(String(200))
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    features_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    drift_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    artifact_path: Mapped[str | None] = mapped_column(String(500))
    data_source: Mapped[str] = mapped_column(String(20), nullable=False)
    is_experimental: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    trained_at: Mapped[datetime] = ts(default=utcnow, nullable=False)


class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    __table_args__ = (Index("ix_analysis_pole_time", "streetlight_id", "evaluated_at"),
                      CheckConstraint(_in("data_source", DataSource), name="data_source_enum"),
                      CheckConstraint(_in("verification_status", VerificationStatus), name="verification_enum"))
    id: Mapped[int] = mapped_column(primary_key=True)
    streetlight_id: Mapped[int] = mapped_column(ForeignKey("streetlights.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("ml_models.id", ondelete="SET NULL"))
    anomaly_score: Mapped[float | None] = mapped_column(Float)
    is_anomaly: Mapped[bool | None] = mapped_column(Boolean)
    feature_contributions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    solar_slope_pct_per_week: Mapped[float | None] = mapped_column(Float)
    battery_voltage_slope_mv_per_week: Mapped[float | None] = mapped_column(Float)  # a voltage trend, not capacity
    estimated_autonomy_hours: Mapped[float | None] = mapped_column(Float)
    data_source: Mapped[str] = mapped_column(String(20), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), default="inferred")
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    limitations_json: Mapped[list[Any]] = mapped_column(JSON, default=list)
    evaluated_at: Mapped[datetime] = ts(default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    target_type: Mapped[str | None] = mapped_column(String(60))
    target_id: Mapped[str | None] = mapped_column(String(64))
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # includes prev_hash/hash chain
    created_at: Mapped[datetime] = ts(default=utcnow, nullable=False, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = ts(default=utcnow, onupdate=utcnow)


ALL_TABLES = [Streetlight, HardwareComponent, DeviceIdentifier, SensorReading, WeatherIrradiance,
              EnergyRecord, DiagnosticRule, Incident, FaultEvent, WorkOrder, FirmwareVersion,
              DeviceCommunication, MLModel, AnalysisResult, AuditLog, SystemSetting]
