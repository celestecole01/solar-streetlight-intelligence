import math
from app.services.energy import EnergyPoint as P, integrate_energy


def test_constant_power_one_hour():
    pts = [P(i * 60, 10.0) for i in range(61)]
    r = integrate_energy(pts, max_gap_sec=120, window_sec=3600)
    assert math.isclose(r.total_wh, 10.0, rel_tol=1e-9)
    assert r.valid_intervals == 60 and r.coverage_pct == 100.0


def test_trapezoid_ramp_irregular_intervals():
    r = integrate_energy([P(0, 0), P(100, 10), P(400, 10)], max_gap_sec=300)
    assert math.isclose(r.total_wh, (5 * 100 + 10 * 300) / 3600)


def test_large_gap_creates_no_phantom_energy():
    r = integrate_energy([P(0, 10), P(60, 10), P(3600, 10), P(3660, 10)], max_gap_sec=300, window_sec=3660)
    assert r.skipped_intervals == 1 and r.valid_intervals == 2
    assert math.isclose(r.total_wh, 10 * 120 / 3600)
    assert r.coverage_pct < 5


def test_duplicates_and_out_of_order():
    pts = [P(120, 10), P(0, 10), P(60, 10), P(60, 999)]
    r = integrate_energy(pts, max_gap_sec=300)
    assert r.duplicates_dropped == 1
    assert math.isclose(r.total_wh, 10 * 120 / 3600)


def test_invalid_and_bad_quality_points_excluded():
    pts = [P(0, 10), P(60, float("nan")), P(120, -5), P(180, 10, "sensor_fault"), P(240, 10, "stale"), P(300, 10)]
    r = integrate_energy(pts, max_gap_sec=600)
    assert r.points_excluded == 4 and r.valid_intervals == 1


def test_suspect_excluded_by_default_included_on_request():
    pts = [P(0, 10), P(60, 10, "suspect"), P(120, 10)]
    assert integrate_energy(pts, 300).valid_intervals == 1
    assert integrate_energy(pts, 300, include_suspect=True).valid_intervals == 2


def test_empty_and_single_point():
    assert integrate_energy([], 300).total_wh == 0.0
    assert integrate_energy([P(0, 5)], 300).valid_intervals == 0
