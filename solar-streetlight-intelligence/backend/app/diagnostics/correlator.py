"""Incident correlation (pure): group simultaneous symptoms into ONE probable root cause.
Root causes are always 'probable' (verification_status 'inferred') until a technician confirms."""
from dataclasses import dataclass

SEV_ORDER = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


@dataclass(frozen=True)
class Template:
    root_cause: str
    core: frozenset
    supporting: frozenset
    checklist: tuple
    description: str


TEMPLATES = [
    Template("battery_degradation", frozenset({"FAULT_LOW_BATTERY", "FAULT_REDUCED_RUNTIME", "FAULT_ABNORMAL_DISCHARGE"}),
             frozenset({"FAULT_COMMS_LOSS"}), ("Measure rest voltage after 30 min without load", "Load-test battery",
             "Inspect terminals for corrosion"), "Battery degradation (voltage and runtime symptoms; capacity not measured)"),
    Template("panel_soiling_or_shading", frozenset({"FAULT_SOLAR_UNDERPERFORMANCE"}), frozenset(),
             ("Photograph panel surface", "Clean and re-measure", "Check new shading"),
             "Panel soiling or shading (low yield relative to compatible peers)"),
    Template("charge_controller", frozenset({"FAULT_CHARGE_CONTROLLER"}), frozenset({"FAULT_SOLAR_UNDERPERFORMANCE"}),
             ("Check controller PV input and battery output", "Inspect controller LEDs/fuse"),
             "Charge-controller or charging path problem (solar present, battery not charging)"),
    Template("led_open_or_driver", frozenset({"FAULT_LED_OPEN"}), frozenset({"FAULT_REDUCED_RUNTIME"}),
             ("Inspect LED connector", "Measure LED current", "Check driver MOSFET"), "LED or driver open circuit"),
    Template("led_overload", frozenset({"FAULT_LED_ABNORMAL_LOAD"}), frozenset({"FAULT_LOW_BATTERY"}),
             ("Inspect LED for shorted strings", "Measure LED current"), "LED abnormal load"),
    Template("parasitic_load", frozenset({"FAULT_PARASITIC_DRAIN"}), frozenset({"FAULT_ABNORMAL_DISCHARGE", "FAULT_LOW_BATTERY"}),
             ("Disconnect auxiliary loads and re-measure standby current", "Inspect wiring for leakage"),
             "Unmetered standby/parasitic load"),
    Template("sensor_issue", frozenset({"FAULT_SENSOR_FAILURE"}), frozenset(),
             ("Power-cycle node", "Check sensor wiring/I2C", "Compare with multimeter"),
             "Sensor problem (not a confirmed hardware fault)"),
    Template("communication_issue", frozenset({"FAULT_COMMS_LOSS"}), frozenset(),
             ("Check Wi-Fi RSSI at pole", "Verify gateway power"), "Communication loss"),
    Template("restart_loop", frozenset({"FAULT_RESTART_LOOP"}), frozenset(),
             ("Check supply brown-out", "Inspect firmware watchdog logs"), "Device restart loop"),
]


def correlate(active_faults: list[dict]) -> list[dict]:
    """active_faults: dicts with fault_type and severity. Returns incident candidates (ordered by score)."""
    types = {f["fault_type"] for f in active_faults}
    by_type = {f["fault_type"]: f for f in active_faults}
    results = []
    sensor_active = "FAULT_SENSOR_FAILURE" in types
    for tpl in TEMPLATES:
        core_hit = tpl.core & types
        if not core_hit:
            continue
        sup_hit = tpl.supporting & types
        matched = core_hit | sup_hit
        conf = min(0.85, 0.35 + 0.15 * len(core_hit) + 0.08 * len(sup_hit))
        ruled_out = [t.root_cause for t in TEMPLATES if t.root_cause != tpl.root_cause and not (t.core & types)]
        notes = []
        if sensor_active and tpl.root_cause != "sensor_issue":
            conf *= 0.6
            notes.append("A sensor-failure symptom is active, so measurements behind this inference may be unreliable.")
        sev = max((by_type[t]["severity"] for t in matched), key=lambda s: SEV_ORDER[s])
        results.append({"root_cause_type": tpl.root_cause, "probable": True, "verification_status": "inferred",
                        "description": tpl.description, "correlated_faults": sorted(matched),
                        "correlated_fault_count": len(matched), "severity": sev, "confidence": round(conf, 2),
                        "ruled_out": ruled_out, "checklist": list(tpl.checklist), "notes": notes,
                        "limitations": ["Probable cause only; confirm with a field inspection."]})
    if sensor_active:   # a sensor problem must not produce confident hardware incidents
        for r in results:
            if r["root_cause_type"] != "sensor_issue":
                r["confidence"] = min(r["confidence"], 0.5)
    results.sort(key=lambda r: (r["correlated_fault_count"], r["confidence"]), reverse=True)
    return results


def find_duplicate(open_incidents: list[dict], uid: str, root_cause: str) -> dict | None:
    for inc in open_incidents:
        if inc["uid"] == uid and inc["root_cause_type"] == root_cause and inc["status"] in ("open", "acknowledged"):
            return inc
    return None


def suppressed(maintenance_until_epoch: float | None, now_epoch: float) -> bool:
    return maintenance_until_epoch is not None and now_epoch < maintenance_until_epoch
