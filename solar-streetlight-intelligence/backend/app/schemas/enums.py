from enum import StrEnum


class DataSource(StrEnum):
    live_esp32 = "live_esp32"
    virtual_twin = "virtual_twin"
    csv_import = "csv_import"
    sample_fixture = "sample_fixture"


class VerificationStatus(StrEnum):
    verified = "verified"
    user_confirmed = "user_confirmed"
    inferred = "inferred"
    unavailable = "unavailable"


class QualityFlag(StrEnum):
    valid = "valid"
    suspect = "suspect"
    sensor_fault = "sensor_fault"
    stale = "stale"


class WorkOrderStatus(StrEnum):
    open = "open"
    assigned = "assigned"
    in_progress = "in_progress"
    verified_closed = "verified_closed"


class TechnicianOutcome(StrEnum):
    true_fault = "true_fault"
    false_positive = "false_positive"
    sensor_issue = "sensor_issue"


class IncidentStatus(StrEnum):
    open = "open"
    acknowledged = "acknowledged"
    resolved = "resolved"


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class FaultType(StrEnum):
    panel_soiling = "panel_soiling"
    partial_shading = "partial_shading"
    battery_sulfation_aging = "battery_sulfation_aging"
    led_open_circuit = "led_open_circuit"
    parasitic_drain = "parasitic_drain"
    sensor_freeze = "sensor_freeze"
    comms_blackout_burst = "comms_blackout_burst"


def values(enum_cls) -> list[str]:
    return [e.value for e in enum_cls]
