import pytest
from app.diagnostics.context import add_peer_residuals, build_contexts
from app.diagnostics.correlator import correlate, find_duplicate, suppressed
from app.diagnostics.seed_rules import SEED_RULES
from app.diagnostics.triage import analyze
from app.dsl import compile_rule
from app.dsl.backtest import backtest
from app.simulator.engine import SimFleet

HOURS = 36
RULES = {name: compile_rule(src) for name, src in SEED_RULES}


def run_fleet(faults=()):
    f = SimFleet(seed=11)
    for uid, ft, sev, start, dur in faults:
        f.inject_fault(uid, ft, sev, start_in_s=start, duration_s=dur)
    by = {}
    for _ in range(HOURS * 60):
        for r in f.tick(60):
            by.setdefault(r["uid"], []).append(r)
    prof = {p.p.uid: {"lat": p.p.lat, "lon": p.p.lon, "panel_rated_w": p.p.panel_rated_w,
                      "battery_nominal_v": p.p.battery_v, "led_rated_w": p.p.led_rated_w} for p in f.poles}
    ctx = {u: build_contexts(rs, prof[u]) for u, rs in by.items()}
    add_peer_residuals(ctx)
    return by, ctx, prof


@pytest.fixture(scope="module")
def healthy():
    return run_fleet()


@pytest.fixture(scope="module")
def faulted():
    return run_fleet([("TWIN-03", "panel_soiling", 0.8, 0, None),
                      ("TWIN-02", "led_open_circuit", 1.0, 2 * 3600, None),
                      ("TWIN-05", "sensor_freeze", 1.0, 20 * 3600, 3 * 3600)])


def count(rule_name, ctx, uid, **kw):
    return backtest(RULES[rule_name].rule, ctx[uid], clear_after_sec=600, **kw)["trigger_count"]


def test_all_eleven_seed_rules_compile():
    assert len(SEED_RULES) == 11 and all(c.valid for c in RULES.values()), \
        {n: c.errors for n, c in RULES.items() if not c.valid}


def test_healthy_fleet_triggers_no_hardware_rules(healthy):
    _, ctx, _ = healthy
    for name in ("Solar underperformance vs peers", "LED open-circuit indicator", "LED abnormal load",
                 "Sensor failure", "Battery over-discharge", "Reduced LED runtime", "Watchdog restart loop",
                 "Abnormal discharge rate", "Parasitic drain"):
        assert all(count(name, ctx, u) == 0 for u in ctx), name


def test_soiling_detected_only_on_injected_pole(faulted):
    _, ctx, _ = faulted
    n = {u: count("Solar underperformance vs peers", ctx, u) for u in ctx}
    assert n["TWIN-03"] >= 1 and sum(v for u, v in n.items() if u != "TWIN-03") == 0, n


def test_led_open_circuit_detected_only_on_injected_pole(faulted):
    _, ctx, _ = faulted
    n = {u: count("LED open-circuit indicator", ctx, u) for u in ctx}
    assert n["TWIN-02"] >= 1 and sum(v for u, v in n.items() if u != "TWIN-02") == 0, n


def test_sensor_freeze_detected(faulted):
    _, ctx, _ = faulted
    n = {u: count("Sensor failure", ctx, u) for u in ctx}
    assert n["TWIN-05"] >= 1 and sum(v for u, v in n.items() if u != "TWIN-05") == 0, n


def test_comms_loss_rule_on_gap_context():
    r = RULES["Communication loss"].rule
    s = [{"t": 0.0, "data_age_sec": 60.0}, {"t": 60.0, "data_age_sec": 900.0}]
    assert backtest(r, s)["trigger_count"] == 1


def test_restart_loop_rule():
    readings = [{"t": i * 60.0, "boot_id": f"b{i // 5}", "battery_v": 12.5 + 0.001 * i, "led_state": False}
                for i in range(30)]
    ctx = build_contexts(readings, {"lat": 9.97, "lon": 76.28, "panel_rated_w": 20, "battery_nominal_v": 12, "led_rated_w": 5})
    assert backtest(RULES["Watchdog restart loop"].rule, ctx)["trigger_count"] >= 1


def test_triage_flatline_and_cross_channel(faulted):
    by, _, prof = faulted
    frozen = [r for r in by["TWIN-05"] if 21 * 3600 < r["t"] - by["TWIN-05"][0]["t"] < 22 * 3600][:30]
    res = analyze(frozen)
    assert any(x["affected_channel"] == "battery_v" and x["classification"] == "sensor_issue" for x in res)
    assert all(x["verification_status"] == "inferred" and x["recommended_checks"] and x["ruled_out"] for x in res)
    led = [r for r in by["TWIN-02"] if r["led_state"]][-30:]
    t = analyze(led)
    assert any(x["affected_channel"] == "led_i" for x in t)


def test_triage_nan_and_short_window():
    rows = [{"battery_v": 12.5 + 0.01 * i, "solar_v": 0, "t": i} for i in range(12)]
    rows[3]["battery_v"] = float("nan")
    assert any("non-finite" in x["observed_condition"] for x in analyze(rows))
    assert analyze(rows[:5]) == []


def F(t, sev="MEDIUM"):
    return {"fault_type": t, "severity": sev}


def test_correlation_groups_battery_symptoms_into_one_probable_incident():
    r = correlate([F("FAULT_LOW_BATTERY", "HIGH"), F("FAULT_REDUCED_RUNTIME"), F("FAULT_ABNORMAL_DISCHARGE"), F("FAULT_COMMS_LOSS")])
    top = r[0]
    assert top["root_cause_type"] == "battery_degradation" and top["probable"] and top["verification_status"] == "inferred"
    assert top["correlated_fault_count"] == 4 and top["severity"] == "HIGH" and "panel_soiling_or_shading" in top["ruled_out"]
    assert len({x["root_cause_type"] for x in r}) == len(r)


def test_sensor_failure_cascade_caps_confidence():
    r = {x["root_cause_type"]: x for x in correlate([F("FAULT_SENSOR_FAILURE"), F("FAULT_LOW_BATTERY", "HIGH")])}
    assert r["battery_degradation"]["confidence"] <= 0.5 and r["battery_degradation"]["notes"]
    assert correlate([]) == []


def test_duplicate_prevention_and_suppression():
    open_inc = [{"uid": "P1", "root_cause_type": "battery_degradation", "status": "open"},
                {"uid": "P1", "root_cause_type": "sensor_issue", "status": "resolved"}]
    assert find_duplicate(open_inc, "P1", "battery_degradation") is open_inc[0]
    assert find_duplicate(open_inc, "P1", "sensor_issue") is None
    assert find_duplicate(open_inc, "P2", "battery_degradation") is None
    assert suppressed(1000.0, 500.0) and not suppressed(1000.0, 1500.0) and not suppressed(None, 1.0)
