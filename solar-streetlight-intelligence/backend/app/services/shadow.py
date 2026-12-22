"""Device Shadow (desired vs reported configuration). Pure functions over any object exposing
desired_config_json, reported_config_json and shadow_version."""
from copy import deepcopy

ALLOWED = {"dimming_schedule", "telemetry_interval_sec", "led_max_pwm_pct", "low_battery_cutoff_v",
           "maintenance_mode"}


def validate_desired(patch: dict) -> list[str]:
    errs = []
    if not isinstance(patch, dict) or not patch:
        return ["patch must be a non-empty object"]
    for k, v in patch.items():
        if k not in ALLOWED:
            errs.append(f"unknown key {k!r}")
        elif k == "telemetry_interval_sec" and not (isinstance(v, int) and not isinstance(v, bool) and 5 <= v <= 3600):
            errs.append("telemetry_interval_sec must be an integer in [5, 3600]")
        elif k == "led_max_pwm_pct" and not (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100):
            errs.append("led_max_pwm_pct must be within [0, 100]")
        elif k == "low_battery_cutoff_v" and not (isinstance(v, (int, float)) and not isinstance(v, bool) and 9 <= v <= 14):
            errs.append("low_battery_cutoff_v must be within [9, 14]")
        elif k == "maintenance_mode" and not isinstance(v, bool):
            errs.append("maintenance_mode must be boolean")
        elif k == "dimming_schedule":
            if not isinstance(v, list) or len(v) > 12:
                errs.append("dimming_schedule must be a list of at most 12 slots")
            else:
                for s in v:
                    ok = (isinstance(s, dict) and set(s) == {"start_h", "end_h", "pwm"}
                          and all(isinstance(s[x], (int, float)) and not isinstance(s[x], bool) for x in s)
                          and 0 <= s["start_h"] < 24 and 0 <= s["end_h"] <= 24 and 0 <= s["pwm"] <= 100)
                    if not ok:
                        errs.append("each slot needs numeric start_h [0,24), end_h [0,24], pwm [0,100]")
                        break
    return errs


def apply_desired(sl, patch: dict) -> int:
    errs = validate_desired(patch)
    if errs:
        raise ValueError("; ".join(errs))
    merged = deepcopy(sl.desired_config_json or {})
    merged.update(deepcopy(patch))
    sl.desired_config_json = merged          # reassign: SQLAlchemy does not track in-place JSON edits
    sl.shadow_version = (sl.shadow_version or 0) + 1
    return sl.shadow_version


def compute_delta(desired: dict, reported: dict) -> dict:
    return {k: v for k, v in (desired or {}).items() if (reported or {}).get(k) != v}


def apply_report(sl, reported: dict, acked_version: int) -> dict:
    if acked_version > (sl.shadow_version or 0):
        raise ValueError("acknowledged version is newer than the server's desired version")
    clean = {k: v for k, v in reported.items() if k in ALLOWED}
    sl.reported_config_json = {**clean, "_version": acked_version}
    return shadow_view(sl)


def shadow_view(sl) -> dict:
    rep = sl.reported_config_json or {}
    delta = compute_delta(sl.desired_config_json, {k: v for k, v in rep.items() if k != "_version"})
    return {"version": sl.shadow_version or 0, "desired": sl.desired_config_json or {},
            "reported": {k: v for k, v in rep.items() if k != "_version"},
            "reported_version": rep.get("_version"), "delta": delta,
            "in_sync": rep.get("_version") == (sl.shadow_version or 0) and not delta}
