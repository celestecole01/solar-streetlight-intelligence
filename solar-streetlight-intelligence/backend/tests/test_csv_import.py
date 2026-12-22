from pathlib import Path
from app.services.csv_import import parse_csv
from app.services.clearsky import clear_sky_expected_wh

SAMPLE = Path(__file__).resolve().parents[2] / "sample_data" / "normal_fleet.csv"


def test_sample_fixture_file_keeps_sample_label():
    r = parse_csv(SAMPLE.read_text())
    assert r.source == "sample_fixture" and not r.errors
    assert len(r.rows) == 6 and r.row_count == 6 * 1440


def test_csv_cannot_claim_live_provenance():
    txt = "streetlight_uid,recorded_at,battery_v,data_source\nP1,2026-01-01T00:00:00Z,12.5,live_esp32\n"
    r = parse_csv(txt)
    assert r.source == "csv_import" and r.row_count == 1


def test_bad_rows_reported_not_fatal():
    txt = "streetlight_uid,recorded_at,battery_v\nP1,2026-01-01T00:00:00Z,12.5\nP1,not-a-date,12.5\nP1,2026-01-01T00:01:00Z,abc\n"
    r = parse_csv(txt)
    assert r.row_count == 1 and len(r.errors) == 2


def test_missing_columns_and_default_uid_and_row_limit():
    assert parse_csv("recorded_at,battery_v\n2026-01-01T00:00:00Z,12\n").errors
    assert parse_csv("battery_v\n12\n").errors
    ok = parse_csv("recorded_at,battery_v\n2026-01-01T00:00:00Z,12\n", default_uid="P9")
    assert ok.row_count == 1 and "P9" in ok.rows
    lim = parse_csv("recorded_at,battery_v\n" + "2026-01-01T00:00:00Z,12\n" * 5, default_uid="P", max_rows=3)
    assert lim.row_count == 3 and lim.errors


def test_clear_sky_expected_daily_wh_plausible():
    start = 1781913600.0 - 5.5 * 3600  # near local midnight in IST for a June day
    wh = clear_sky_expected_wh(9.97, 76.28, 20.0, start, start + 86400)
    assert 60 < wh < 160


def test_hostile_values_are_rejected_per_row_not_fatal():
    txt = ("streetlight_uid,recorded_at,sequence_no,battery_v,rssi_dbm\n"
           "P,2026-01-01T00:00:00Z,1,12.5,-60\n"
           "P,2026-01-01T00:01:00Z,99999999999999999999999,12.5,-60\n"      # would overflow SQLite INTEGER
           "P,0001-01-01T00:00:00Z,2,12.5,-60\n"                             # absurd timestamps
           "P,9999-12-31T00:00:00Z,3,12.5,-60\n"
           "P,2026-01-01T00:02:00Z,4,12.5,999999999999\n")                   # rssi out of range becomes unknown
    r = parse_csv(txt)
    assert r.row_count == 2 and len(r.errors) == 3
    assert r.rows["P"][-1]["rssi_dbm"] is None
