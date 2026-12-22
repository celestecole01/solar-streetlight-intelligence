import pytest
from app.services.energy import EnergyPoint, integrate_energy
from app.simulator.engine import FAULT_TYPES, SimFleet


def run(fleet, hours=24, dt=60):
    out = []
    for _ in range(int(hours * 3600 / dt)):
        out.extend(fleet.tick(dt))
    return out


def by_uid(readings, uid):
    return [r for r in readings if r["uid"] == uid]


def daily_wh(readings):
    pts = [EnergyPoint(r["t"], r["solar_w"]) for r in readings]
    return integrate_energy(pts, 300, 86400).total_wh


def test_six_poles_all_virtual_twin():
    f = SimFleet(seed=1)
    out = run(f, hours=1)
    assert len(f.poles) == 6 and {r["data_source"] for r in out} == {"virtual_twin"}
    assert "soc" not in out[0]


def test_deterministic_same_seed():
    a = run(SimFleet(seed=5), hours=3)
    b = run(SimFleet(seed=5), hours=3)
    assert a == b
    assert a != run(SimFleet(seed=6), hours=3)


def test_day_night_and_power_limit():
    out = by_uid(run(SimFleet(seed=2)), "TWIN-01")
    day = [r for r in out if r["solar_w"] > 1]
    night_led = [r for r in out if r["led_state"]]
    assert day and night_led
    assert max(r["solar_w"] for r in out) <= 20 * 1.1 + 1e-9
    assert all(r["solar_w"] == 0 for r in night_led)


def test_battery_charges_in_day_and_discharges_at_night():
    f = SimFleet(seed=3)
    socs = []
    for _ in range(24 * 60):
        f.tick(60)
        socs.append(f.poles[0].truth()["soc"])
    assert max(socs) > socs[0] or max(socs) == 1.0
    assert min(socs[-300:]) < max(socs)


def test_unknown_fault_and_bad_severity_rejected():
    f = SimFleet(seed=1)
    with pytest.raises(ValueError):
        f.inject_fault("TWIN-01", "nope")
    with pytest.raises(ValueError):
        f.inject_fault("TWIN-01", "panel_soiling", severity=2)
    assert len(FAULT_TYPES) == 7


def test_soiling_reduces_generation_and_clear_restores():
    base = daily_wh(by_uid(run(SimFleet(seed=4)), "TWIN-02"))
    f = SimFleet(seed=4)
    f.inject_fault("TWIN-02", "panel_soiling", severity=0.8)
    soiled = daily_wh(by_uid(run(f), "TWIN-02"))
    assert soiled < 0.75 * base
    f2 = SimFleet(seed=4)
    f2.inject_fault("TWIN-02", "panel_soiling", 0.8)
    assert f2.clear_faults("TWIN-02") == 1
    assert abs(daily_wh(by_uid(run(f2), "TWIN-02")) - base) < 1e-6


def test_partial_shading_only_in_window():
    f = SimFleet(seed=4)
    f.inject_fault("TWIN-03", "partial_shading", 1.0, start_in_s=9 * 3600, duration_s=3 * 3600)
    base = by_uid(run(SimFleet(seed=4)), "TWIN-03")
    shaded = by_uid(run(f), "TWIN-03")
    t0 = base[0]["t"]
    for b, s in zip(base, shaded):
        h = (b["t"] - t0) / 3600
        if h < 8.9:
            assert abs(b["solar_w"] - s["solar_w"]) < 1e-9
    mid = [(b, s) for b, s in zip(base, shaded) if 10 <= (b["t"] - t0) / 3600 <= 11 and b["solar_w"] > 1]
    assert mid and all(s["solar_w"] < 0.5 * b["solar_w"] for b, s in mid)


def test_led_open_circuit_commands_pwm_without_current():
    f = SimFleet(seed=1)
    f.inject_fault("TWIN-01", "led_open_circuit", 1.0)
    r = [x for x in by_uid(run(f), "TWIN-01") if x["led_state"]]
    assert r and all(x["led_pwm_pct"] > 0 and x["led_i"] == 0 for x in r)


def test_parasitic_drain_lowers_battery_without_measured_load():
    a, b = SimFleet(seed=8), SimFleet(seed=8)
    b.inject_fault("TWIN-01", "parasitic_drain", 1.0)
    ra, rb = by_uid(run(a), "TWIN-01"), by_uid(run(b), "TWIN-01")
    assert b.poles[0].truth()["soc"] < a.poles[0].truth()["soc"]
    assert [x["led_w"] for x in ra] == [x["led_w"] for x in rb]


def test_battery_aging_increases_voltage_sag_under_load():
    a, b = SimFleet(seed=9), SimFleet(seed=9)
    b.inject_fault("TWIN-01", "battery_sulfation_aging", 1.0)
    ra, rb = by_uid(run(a), "TWIN-01"), by_uid(run(b), "TWIN-01")
    la = [r["battery_v"] for r in ra if r["led_state"]][:30]
    lb = [r["battery_v"] for r in rb if r["led_state"]][:30]
    assert sum(lb) / 30 < sum(la) / 30


def test_sensor_freeze_constant_readings():
    f = SimFleet(seed=1, start_epoch=1781000000.0)
    f.inject_fault("TWIN-01", "sensor_freeze", 1.0, start_in_s=0, duration_s=3 * 3600)
    out = by_uid(run(f, hours=2), "TWIN-01")
    assert len({r["battery_v"] for r in out}) == 1 and len({r["solar_w"] for r in out}) == 1


def test_comms_blackout_buffers_then_replays_in_order():
    f = SimFleet(seed=1)
    f.inject_fault("TWIN-01", "comms_blackout_burst", 1.0, start_in_s=0, duration_s=600)
    delivered = []
    counts = []
    for _ in range(20):
        got = [r for r in f.tick(60) if r["uid"] == "TWIN-01"]
        counts.append(len(got))
        delivered.extend(got)
    assert counts[:9] == [0] * 9 and max(counts) > 1
    seqs = [r["sequence_no"] for r in delivered]
    assert seqs == sorted(seqs) == list(range(len(seqs)))


def test_speed_360x_completes_day_in_four_minutes():
    assert 86400 / SimFleet.sim_seconds_per_wall_second(360) == 240
    with pytest.raises(ValueError):
        SimFleet.sim_seconds_per_wall_second(7)
