"""Builds the per-sample context (raw + derived fields) that DSL rules evaluate. Pure, no DB.

Derived-field assumptions are documented in docs/rule_dsl.md. In particular `solar_yield_ratio`
compares measured PV power with a CLEAR-SKY estimate smoothed over 3 h, so persistent overcast weather
lowers it; rules therefore pair it with a peer comparison before claiming underperformance."""
import bisect
import statistics
from datetime import datetime, timezone

import numpy as np

from app.services.clearsky import clear_sky_ghi, solar_position

SYSTEM_EFF = 0.9 * 0.98
RATIO_WINDOW_S = 3 * 3600
SLOPE_WINDOW_S = 3600


def build_contexts(readings: list[dict], profile: dict) -> list[dict]:
    """readings sorted by t. profile: lat, lon, panel_rated_w, battery_nominal_v, led_rated_w."""
    n = len(readings)
    ts = [r["t"] for r in readings]
    el = [solar_position(profile["lat"], profile["lon"], datetime.fromtimestamp(t, tz=timezone.utc))[0] for t in ts]
    exp_w = [profile["panel_rated_w"] * clear_sky_ghi(e) / 1000 * SYSTEM_EFF if e > 15 else 0.0 for e in el]
    cum_meas, cum_exp, cum_dark, cum_dark_on = [0.0], [0.0], [0], [0]
    for i, r in enumerate(readings):
        day = exp_w[i] > 0
        cum_meas.append(cum_meas[-1] + ((r.get("solar_w") or 0.0) if day else 0.0))
        cum_exp.append(cum_exp[-1] + exp_w[i])
        dark = el[i] < -3
        cum_dark.append(cum_dark[-1] + dark)
        cum_dark_on.append(cum_dark_on[-1] + (dark and bool(r.get("led_state"))))
    out = []
    for i, r in enumerate(readings):
        t = ts[i]
        c = {k: r.get(k) for k in ("solar_v", "solar_i", "solar_w", "battery_v", "led_i", "led_w", "led_pwm_pct",
                                    "led_state", "temp_c", "ambient_lux", "rssi_dbm")}
        c["t"] = t
        c["quality_flag"] = r.get("quality_flag", "valid")
        c["quality_bad"] = c["quality_flag"] != "valid"
        c["is_night"] = el[i] < -3
        c["data_age_sec"] = (t - ts[i - 1]) if i else 0.0
        lo = bisect.bisect_left(ts, t - RATIO_WINDOW_S)
        e_sum, m_sum = cum_exp[i + 1] - cum_exp[lo], cum_meas[i + 1] - cum_meas[lo]
        c["solar_yield_ratio"] = (m_sum / e_sum) if (e_sum > 0 and sum(1 for x in exp_w[lo:i + 1] if x > 0) >= 20) else None
        pwm = r.get("led_pwm_pct") or 0
        c["led_current_ratio"] = None
        if r.get("led_state") and pwm > 0 and r.get("led_i") is not None:
            exp_i = profile["led_rated_w"] / profile["battery_nominal_v"] * pwm / 100
            c["led_current_ratio"] = r["led_i"] / exp_i if exp_i > 0 else None
        lo = bisect.bisect_left(ts, t - SLOPE_WINDOW_S)
        seg = [(ts[j], readings[j].get("battery_v")) for j in range(lo, i + 1)
               if readings[j].get("battery_v") is not None and readings[j].get("quality_flag", "valid") == "valid"]
        c["battery_slope_mv_per_h"] = None
        if len(seg) >= 6 and seg[-1][0] - seg[0][0] >= 1800:
            x = np.array([s[0] for s in seg]) / 3600.0
            y = np.array([s[1] for s in seg]) * 1000.0
            c["battery_slope_mv_per_h"] = float(np.polyfit(x - x[0], y, 1)[0])
        lo = bisect.bisect_left(ts, t - 86400)
        dark = cum_dark[i + 1] - cum_dark[lo]
        c["led_runtime_ratio"] = ((cum_dark_on[i + 1] - cum_dark_on[lo]) / dark) if dark >= 60 else None
        last10 = [readings[j].get("battery_v") for j in range(max(0, i - 9), i + 1)]
        c["sensor_flatline"] = len(last10) == 10 and None not in last10 and len(set(last10)) == 1
        lo = bisect.bisect_left(ts, t - 3600)
        c["restarts_1h"] = len({readings[j].get("boot_id") for j in range(lo, i + 1)}) - 1
        c["peer_residual_pct"] = None
        out.append(c)
    return out


def add_peer_residuals(ctx_by_uid: dict[str, list[dict]], min_peers: int = 3, bin_sec: int = 300) -> None:
    """Time-aligned (5-minute bins). Residual = (own ratio - peer median) / peer median * 100.
    Needs >= min_peers other poles with a ratio in the same bin; otherwise the field stays None (unknown)."""
    by_bin: dict[str, dict[int, float]] = {u: {} for u in ctx_by_uid}
    for u, rows in ctx_by_uid.items():
        for c in rows:
            if c["solar_yield_ratio"] is not None:
                by_bin[u][int(c["t"] // bin_sec)] = c["solar_yield_ratio"]
    for u, rows in ctx_by_uid.items():
        for c in rows:
            k = int(c["t"] // bin_sec)
            own = c["solar_yield_ratio"]
            peers = [by_bin[p][k] for p in ctx_by_uid if p != u and k in by_bin[p]]
            if own is not None and len(peers) >= min_peers:
                med = statistics.median(peers)
                if med > 0:
                    c["peer_residual_pct"] = 100.0 * (own - med) / med
