"""Theil-Sen robust trends (median of pairwise slopes). Pure numpy.
Battery voltage trends are VOLTAGE trends only; they are not evidence of capacity loss."""
import numpy as np

MAX_PAIR_POINTS = 400


def theil_sen(x, y) -> dict:
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) > MAX_PAIR_POINTS:                       # deterministic thinning keeps O(n^2) bounded
        idx = np.linspace(0, len(x) - 1, MAX_PAIR_POINTS).astype(int)
        x, y = x[idx], y[idx]
    i, j = np.triu_indices(len(x), k=1)
    dx = x[j] - x[i]
    ok = dx != 0
    slopes = (y[j] - y[i])[ok] / dx[ok]
    if slopes.size == 0:
        raise ValueError("need at least two distinct x values")
    slope = float(np.median(slopes))
    return {"slope": slope, "intercept": float(np.median(y - slope * x)),
            "slope_low": float(np.percentile(slopes, 10)), "slope_high": float(np.percentile(slopes, 90))}


def trend_analysis(days: list[float], values: list[float], coverage_pct: float, threshold: float | None = None,
                   min_obs: int = 14, min_coverage_pct: float = 70.0, max_horizon_days: float = 365.0,
                   kind: str = "generic") -> dict:
    n = len(values)
    res = {"kind": kind, "n_observations": n, "coverage_pct": coverage_pct, "slope_per_day": None,
           "slope_ci_80": None, "days_to_threshold": None, "status": "", "limitations": []}
    if kind == "battery_voltage":
        res["limitations"].append("This is a battery VOLTAGE trend; it does not prove capacity degradation.")
    if n < min_obs:
        res["status"] = f"insufficient_observations (need {min_obs}, have {n})"
        return res
    if coverage_pct < min_coverage_pct:
        res["status"] = f"insufficient_coverage (need {min_coverage_pct:.0f}%, have {coverage_pct:.0f}%)"
        return res
    fit = theil_sen(days, values)
    res["slope_per_day"] = fit["slope"]
    res["slope_ci_80"] = [fit["slope_low"], fit["slope_high"]]
    res["status"] = "ok"
    if threshold is not None:
        last = fit["intercept"] + fit["slope"] * max(days)
        lo, hi = fit["slope_low"], fit["slope_high"]
        crossing_dir = -1 if threshold < last else 1
        same_sign = lo * crossing_dir > 0 and hi * crossing_dir > 0     # whole 80% band heads toward threshold
        if not same_sign:
            res["days_to_threshold"] = None
            res["limitations"].append("Days-to-threshold withheld: the slope's uncertainty band includes no-trend or the opposite direction.")
        else:
            d = (threshold - last) / fit["slope"]
            if 0 <= d <= max_horizon_days:
                res["days_to_threshold"] = round(d, 1)
                res["days_to_threshold_range"] = sorted(round((threshold - last) / s, 1) for s in (lo, hi))
            else:
                res["limitations"].append(f"Projected crossing is beyond {max_horizon_days:.0f} days; not reported.")
        res["limitations"].append("Linear extrapolation; real degradation is rarely linear.")
    return res
