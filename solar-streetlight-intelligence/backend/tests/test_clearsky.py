from datetime import datetime, timezone
from app.services.clearsky import clear_sky_ghi, solar_position, estimate


def test_kochi_solstice_noon_elevation():
    el, az = solar_position(9.97, 76.28, datetime(2026, 6, 21, 6, 55, tzinfo=timezone.utc))
    assert 74 <= el <= 79
    assert 0 <= az < 360


def test_night_has_no_irradiance():
    el, _ = solar_position(9.97, 76.28, datetime(2026, 6, 21, 18, 30, tzinfo=timezone.utc))
    assert el < 0 and clear_sky_ghi(el) == 0.0


def test_ghi_monotonic_and_bounded():
    vals = [clear_sky_ghi(e) for e in (5, 20, 45, 70, 90)]
    assert vals == sorted(vals) and vals[-1] < 1100


def test_estimate_is_labelled_inferred_with_limitations():
    e = estimate(9.97, 76.28, datetime(2026, 6, 21, 6, 55, tzinfo=timezone.utc))
    assert e["verification_status"] == "inferred" and e["limitations"]
