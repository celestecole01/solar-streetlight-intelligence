from types import SimpleNamespace
import pytest
from app.services.shadow import apply_desired, apply_report, compute_delta, shadow_view, validate_desired


def pole():
    return SimpleNamespace(desired_config_json={}, reported_config_json={}, shadow_version=0)


def test_validation_rules():
    assert validate_desired({"telemetry_interval_sec": 60}) == []
    assert validate_desired({"telemetry_interval_sec": 1})
    assert validate_desired({"led_max_pwm_pct": 101})
    assert validate_desired({"nope": 1}) and validate_desired({}) and validate_desired({"maintenance_mode": "yes"})
    assert validate_desired({"dimming_schedule": [{"start_h": 18, "end_h": 22, "pwm": 80}]}) == []
    assert validate_desired({"dimming_schedule": [{"start_h": 18, "end_h": 22}]})
    assert validate_desired({"telemetry_interval_sec": True})


def test_version_increments_and_delta_until_acknowledged():
    p = pole()
    assert apply_desired(p, {"telemetry_interval_sec": 30}) == 1
    v = shadow_view(p)
    assert v["delta"] == {"telemetry_interval_sec": 30} and not v["in_sync"]
    apply_report(p, {"telemetry_interval_sec": 30}, 1)
    assert shadow_view(p)["in_sync"]
    apply_desired(p, {"led_max_pwm_pct": 70})
    assert not shadow_view(p)["in_sync"]                    # new version not yet acknowledged


def test_invalid_patch_does_not_bump_version_and_future_ack_rejected():
    p = pole()
    with pytest.raises(ValueError):
        apply_desired(p, {"telemetry_interval_sec": 0})
    assert p.shadow_version == 0
    with pytest.raises(ValueError):
        apply_report(p, {}, 5)


def test_compute_delta():
    assert compute_delta({"a": 1, "b": 2}, {"a": 1, "b": 3}) == {"b": 2}
