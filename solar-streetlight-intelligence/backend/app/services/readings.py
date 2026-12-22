"""Reading normalisation shared by device ingestion, CSV import and the simulator (pure)."""
import math
from datetime import datetime, timezone

NUMERIC = ("solar_v", "solar_i", "solar_w", "battery_v", "led_i", "led_w", "led_pwm_pct", "temp_c", "ambient_lux")
MAX_SEQ = 2**31 - 1                      # keeps values inside SQLite INTEGER and firmware uint32 sanity
MIN_TIME = datetime(2000, 1, 1, tzinfo=timezone.utc)
MAX_TIME = datetime(2100, 1, 1, tzinfo=timezone.utc)
ALLOWED_SOURCES = ("live_esp32", "virtual_twin", "csv_import", "sample_fixture")


def to_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def normalize_reading(raw: dict) -> dict:
    """Return a dict with aware-UTC recorded_at and epoch 't'. Raises ValueError on unusable input."""
    ts = raw.get("recorded_at")
    if isinstance(ts, str):
        ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if not isinstance(ts, datetime):
        raise ValueError("recorded_at missing or invalid")
    ts = to_utc(ts)
    if not (MIN_TIME <= ts <= MAX_TIME):
        raise ValueError("recorded_at is outside 2000-01-01..2100-01-01")
    seq = raw.get("sequence_no")
    if not isinstance(seq, int) or isinstance(seq, bool) or not (0 <= seq <= MAX_SEQ):
        raise ValueError(f"sequence_no must be an integer in 0..{MAX_SEQ}")
    boot = raw.get("boot_id")
    if not isinstance(boot, str) or not (1 <= len(boot) <= 64):
        raise ValueError("boot_id must be a string of 1-64 characters")
    rssi = raw.get("rssi_dbm")
    rssi = rssi if isinstance(rssi, int) and not isinstance(rssi, bool) and -200 <= rssi <= 50 else None
    led = raw.get("led_state")
    out = {"boot_id": boot, "sequence_no": seq, "recorded_at": ts, "t": ts.timestamp(),
           "led_state": led if isinstance(led, bool) else None, "rssi_dbm": rssi}
    for k in NUMERIC:
        v = raw.get(k)
        out[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    return out


def finite_or_none(v):
    return None if v is None or (isinstance(v, float) and not math.isfinite(v)) else v
