import csv, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from generate_sample_data import generate_fleet_rows, FIELDS


def test_generator_is_deterministic_and_labelled():
    a = generate_fleet_rows(seed=7, hours=2); b = generate_fleet_rows(seed=7, hours=2)
    assert a == b and len(a) > 0
    assert {r["data_source"] for r in a} == {"sample_fixture"}
    assert set(a[0]) == set(FIELDS)
    assert all(r["solar_w"] <= 20 * 1.1 for r in a)
