import pytest
from app.services.optimizer import Slot, optimize

SLOTS = [Slot(18, 22, 3.0), Slot(22, 2, 2.0), Slot(2, 6, 1.0)]


def test_plenty_of_energy_keeps_full_brightness():
    r = optimize(SLOTS, usable_wh=100, led_rated_w=5)
    assert all(s["pwm_pct"] == 100 for s in r["slots"]) and r["blackout_risk"] in ("low", "medium")


def test_tight_budget_dims_least_important_first_and_fits():
    r = optimize(SLOTS, usable_wh=40, led_rated_w=5)
    p = [s["pwm_pct"] for s in r["slots"]]
    assert p[2] <= p[1] <= p[0] and p[2] < 100
    assert r["estimated_energy_wh"] <= r["energy_budget_wh"] + 1e-9
    assert r["estimated_saving_wh"] > 0 and r["confidence"] == "low"


def test_impossible_budget_reports_high_risk():
    r = optimize(SLOTS, usable_wh=5, led_rated_w=5)
    assert r["blackout_risk"] == "high" and all(s["pwm_pct"] == 10 for s in r["slots"])


def test_invalid_inputs():
    with pytest.raises(ValueError):
        optimize([], 10, 5)
    with pytest.raises(ValueError):
        optimize(SLOTS, 10, 5, min_pwm=80, max_pwm=20)
