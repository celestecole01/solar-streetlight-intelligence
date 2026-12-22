from app.services.quality import is_flatline, sequence_gaps, validate_reading


def base(**kw):
    r = {"t": 1000.0, "solar_v": 18.0, "solar_i": 1.0, "solar_w": 18.0, "battery_v": 12.5, "led_pwm_pct": 50}
    r.update(kw)
    return r


def test_valid_reading():
    assert validate_reading(base()).flag == "valid"


def test_nan_and_inf_are_sensor_fault():
    assert validate_reading(base(battery_v=float("nan"))).flag == "sensor_fault"
    assert validate_reading(base(solar_v=float("inf"))).flag == "sensor_fault"


def test_out_of_bounds_is_sensor_fault():
    assert validate_reading(base(led_pwm_pct=150)).flag == "sensor_fault"


def test_power_inconsistency_is_suspect():
    assert validate_reading(base(solar_w=50.0)).flag == "suspect"


def test_out_of_order_and_rate_of_change():
    prev = base(t=1000.0)
    assert validate_reading(base(t=900.0), prev).flag == "suspect"
    assert validate_reading(base(t=1030.0, battery_v=15.0), prev).flag == "suspect"


def test_stale():
    assert validate_reading(base(), ingested_at=1000.0 + 5000).flag == "stale"


def test_flatline_and_gaps():
    assert is_flatline([1.2] * 10) and not is_flatline([1.2] * 9)
    assert not is_flatline([1.2] * 9 + [1.3])
    assert sequence_gaps([1, 2, 5, 6, 9]) == [(2, 5), (6, 9)]
