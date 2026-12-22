"""Telemetry data-quality checks (spec 5.2). Pure functions, no DB."""
import math
from dataclasses import dataclass, field

BOUNDS = {"solar_v": (0, 40), "solar_i": (0, 10), "solar_w": (0, 400), "battery_v": (0, 20),
          "led_i": (0, 10), "led_w": (0, 100), "led_pwm_pct": (0, 100), "temp_c": (-40, 125),
          "ambient_lux": (0, 200000)}
MAX_BATT_V_STEP_PER_MIN = 2.0
STALE_AFTER_SEC = 900


@dataclass
class QualityResult:
    flag: str = "valid"
    reasons: list[str] = field(default_factory=list)

    def raise_to(self, flag: str, reason: str) -> None:
        order = {"valid": 0, "stale": 1, "suspect": 2, "sensor_fault": 3}
        self.reasons.append(reason)
        if order[flag] > order[self.flag]:
            self.flag = flag


def validate_reading(r: dict, prev: dict | None = None, ingested_at: float | None = None,
                     bounds: dict | None = None) -> QualityResult:
    q = QualityResult()
    b = bounds or BOUNDS
    for k, (lo, hi) in b.items():
        v = r.get(k)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            q.raise_to("sensor_fault", f"{k} is not a finite number")
        elif v < lo or v > hi:
            q.raise_to("sensor_fault", f"{k}={v} outside physical bounds [{lo}, {hi}]")
    sv, si, sw = r.get("solar_v"), r.get("solar_i"), r.get("solar_w")
    if None not in (sv, si, sw) and all(isinstance(x, (int, float)) and math.isfinite(x) for x in (sv, si, sw)):
        if abs(sv * si - sw) > 0.1 * max(sv * si, sw) + 0.5:
            q.raise_to("suspect", "solar_w inconsistent with solar_v * solar_i")
    if prev is not None:
        dt = r["t"] - prev["t"]
        if dt <= 0:
            q.raise_to("suspect", "timestamp not after previous reading")
        else:
            bv, pbv = r.get("battery_v"), prev.get("battery_v")
            if bv is not None and pbv is not None and math.isfinite(bv) and math.isfinite(pbv):
                if abs(bv - pbv) / (dt / 60) > MAX_BATT_V_STEP_PER_MIN:
                    q.raise_to("suspect", "impossible battery voltage rate-of-change")
    if ingested_at is not None and ingested_at - r["t"] > STALE_AFTER_SEC:
        q.raise_to("stale", "reading older than stale threshold at ingestion")
    return q


def is_flatline(values: list[float], min_samples: int = 10, eps: float = 0.0) -> bool:
    vals = [v for v in values if v is not None]
    return len(vals) >= min_samples and (max(vals) - min(vals)) <= eps


def sequence_gaps(seqs: list[int]) -> list[tuple[int, int]]:
    """Return (after_seq, next_seq) pairs for missing sequence numbers within one boot_id."""
    s = sorted(set(seqs))
    return [(a, b) for a, b in zip(s, s[1:]) if b - a > 1]
