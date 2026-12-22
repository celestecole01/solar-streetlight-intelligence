"""Sensor and hardware triage (pure). Produces structured, explainable results.
A sensor problem is never reported as a confirmed hardware fault; everything is verification_status 'inferred'."""
import math

from app.services.quality import BOUNDS

CHANNELS = ("solar_v", "solar_i", "solar_w", "battery_v", "led_i", "temp_c", "ambient_lux")


def _result(observed, channel, ruled_out, probable, confidence, evidence, checks, kind):
    return {"observed_condition": observed, "affected_channel": channel, "ruled_out": ruled_out,
            "probable_root_cause": probable, "confidence": round(confidence, 2), "evidence": evidence,
            "recommended_checks": checks, "classification": kind, "verification_status": "inferred",
            "limitations": ["Triage is rule-based inference from telemetry; a technician must confirm on site."]}


def analyze(window: list[dict], profile: dict | None = None) -> list[dict]:
    """window: recent readings (dicts) for ONE pole, time-ordered. Needs >= 10 samples."""
    out: list[dict] = []
    if len(window) < 10:
        return out
    # --- per-channel health
    for ch in CHANNELS:
        vals = [r.get(ch) for r in window]
        present = [v for v in vals if v is not None]
        bad = [v for v in present if not isinstance(v, (int, float)) or not math.isfinite(v)]
        if bad:
            out.append(_result(f"{len(bad)} non-finite values on {ch}", ch, ["real electrical event (NaN/inf is not physical)"],
                               "sensor or ADC read failure", 0.9, {"count": len(bad), "samples": len(window)},
                               ["Reseat sensor connector", "Check I2C pull-ups and wiring"], "sensor_issue"))
            continue
        lo, hi = BOUNDS.get(ch, (-math.inf, math.inf))
        oor = [v for v in present if v < lo or v > hi]
        if len(oor) >= 3:
            out.append(_result(f"{len(oor)} readings on {ch} outside physical bounds [{lo}, {hi}]", ch,
                               ["genuine process value"], "sensor scaling, wiring or calibration problem", 0.8,
                               {"count": len(oor), "bounds": [lo, hi], "example": oor[0]},
                               ["Verify sensor scaling constants", "Compare against a multimeter reading"], "sensor_issue"))
        if ch in ("battery_v", "temp_c") and len(present) >= 10 and len(set(present[-10:])) == 1:
            out.append(_result(f"{ch} constant for the last 10 samples ({present[-1]})", ch,
                               ["a physically constant quantity (battery voltage and temperature drift in normal use)"],
                               "frozen sensor or stuck bus value", 0.75, {"value": present[-1], "samples": 10},
                               ["Power-cycle the node", "Check sensor bus (I2C) communication"], "sensor_issue"))
    # --- cross-channel: LED PWM vs current
    on = [r for r in window if r.get("led_state") and (r.get("led_pwm_pct") or 0) > 20 and r.get("led_i") is not None]
    if len(on) >= 5 and all(r["led_i"] < 0.02 for r in on[-5:]):
        sag = _load_sag(window)
        if sag is not None and sag >= 0.03:
            out.append(_result("LED commanded on but measured current is ~0 A, while battery voltage sags at turn-on",
                               "led_i", ["LED open circuit (a load is still drawing current)"],
                               "current sensor or shunt failure (load present, measurement missing)", 0.6,
                               {"turn_on_sag_v": round(sag, 3), "led_i_last5": [r["led_i"] for r in on[-5:]]},
                               ["Measure LED current with a multimeter", "Inspect INA219 shunt connections"], "sensor_issue"))
        else:
            out.append(_result("LED commanded on but measured current is ~0 A and no battery voltage sag at turn-on",
                               "led_i", ["current sensor failure (no load signature on the battery)"],
                               "LED or LED driver open circuit", 0.65,
                               {"turn_on_sag_v": None if sag is None else round(sag, 3),
                                "led_i_last5": [r["led_i"] for r in on[-5:]]},
                               ["Inspect LED connector and driver MOSFET", "Measure voltage at the LED terminals"],
                               "hardware_candidate"))
    # --- cross-channel: bright ambient light vs low solar output
    bright = [r for r in window if (r.get("ambient_lux") or 0) > 40000 and r.get("solar_w") is not None]
    if len(bright) >= 10 and profile:
        rated = profile["panel_rated_w"]
        if sum(r["solar_w"] for r in bright) / len(bright) < 0.1 * rated:
            peer = profile.get("peer_residual_pct")
            ruled = ["night or heavy shade (ambient light is high)"]
            if peer is not None and peer > -10:
                ruled.append("local panel fault (peers are equally low)")
            out.append(_result("Ambient light is bright but solar power is under 10% of rated",
                               "solar_w", ruled,
                               "light sensor error, charge-controller/MPPT issue, or heavy soiling/shading",
                               0.4 if peer is None else 0.55,
                               {"mean_solar_w": round(sum(r["solar_w"] for r in bright) / len(bright), 2),
                                "rated_w": rated, "peer_residual_pct": peer},
                               ["Inspect panel surface for dirt or shade", "Check controller PV input",
                                "Verify LDR/light sensor reading"], "hardware_candidate"))
    return out


def _load_sag(window: list[dict]) -> float | None:
    for a, b in zip(window, window[1:]):
        if not a.get("led_state") and b.get("led_state") and a.get("battery_v") and b.get("battery_v"):
            return a["battery_v"] - b["battery_v"]
    return None


FIELD_CHECKLISTS = {
    "panel": ["Photograph panel surface", "Clean and re-measure open-circuit voltage", "Check for new shading"],
    "battery": ["Measure rest voltage after 30 min without load", "Inspect terminals for corrosion", "Load-test battery"],
    "led": ["Inspect LED connector", "Measure current with multimeter", "Check driver MOSFET"],
    "comms": ["Check Wi-Fi RSSI at pole", "Verify gateway power", "Inspect antenna connector"],
}
