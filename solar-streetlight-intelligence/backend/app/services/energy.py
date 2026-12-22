"""Gap-safe trapezoidal energy integration (spec 5.12). Pure Python, no DB.

E = sum_i ((P[i] + P[i-1]) / 2) * dt_i, only over intervals with dt <= max_gap_sec.
Intervals longer than max_gap_sec are skipped, never interpolated (no phantom energy).
"""
import math
from dataclasses import dataclass, field

METHOD = "trapezoid_gap_safe_v1"
EXCLUDED_QUALITY = frozenset({"sensor_fault", "stale"})


@dataclass(frozen=True)
class EnergyPoint:
    t: float            # epoch seconds, UTC
    power_w: float | None
    quality: str = "valid"


@dataclass
class EnergyResult:
    total_wh: float
    valid_intervals: int
    skipped_intervals: int
    covered_sec: float
    window_sec: float
    coverage_pct: float
    duplicates_dropped: int
    points_excluded: int
    method: str = METHOD
    max_gap_sec: float = 0.0
    limitations: list[str] = field(default_factory=list)


def _usable(p: EnergyPoint, include_suspect: bool) -> bool:
    if p.power_w is None or not math.isfinite(p.power_w) or p.power_w < 0:
        return False
    if p.quality in EXCLUDED_QUALITY:
        return False
    return include_suspect or p.quality != "suspect"


def integrate_energy(points: list[EnergyPoint], max_gap_sec: float = 300.0,
                     window_sec: float | None = None, include_suspect: bool = False) -> EnergyResult:
    usable = [p for p in points if _usable(p, include_suspect)]
    excluded = len(points) - len(usable)
    usable.sort(key=lambda p: p.t)                       # handles out-of-order input
    dedup: list[EnergyPoint] = []
    dups = 0
    for p in usable:
        if dedup and p.t == dedup[-1].t:
            dups += 1                                    # keep first of identical timestamps
            continue
        dedup.append(p)

    wh = covered = 0.0
    ok = skipped = 0
    for a, b in zip(dedup, dedup[1:]):
        dt = b.t - a.t
        if dt > max_gap_sec:
            skipped += 1
            continue
        wh += (a.power_w + b.power_w) / 2.0 * dt / 3600.0
        covered += dt
        ok += 1

    span = (dedup[-1].t - dedup[0].t) if len(dedup) > 1 else 0.0
    window = window_sec if window_sec else span
    cov = min(100.0, 100.0 * covered / window) if window > 0 else 0.0
    lim = ["Energy is only integrated across intervals no longer than max_gap_sec; gaps are not estimated."]
    if skipped:
        lim.append(f"{skipped} interval(s) skipped because they exceeded max_gap_sec.")
    return EnergyResult(wh, ok, skipped, covered, window, cov, dups, excluded, METHOD, max_gap_sec, lim)
