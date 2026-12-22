import hashlib
import sqlite3
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from app.ml import anomaly
from app.ml.trend import theil_sen, trend_analysis
from app.reports.fleet import build_fleet_csv, build_fleet_pdf
from app.services import firmware as fw
from app.services.backup import backup_database, verify_backup
from app.services.kpis import compute_kpis
from app.services.priority import priority_score, rank_queue
from app.services.workorders import check_transition, close_check, incident_effect

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from generate_sample_data import minimal_elf  # noqa: E402

H = 3600.0


# ---------- Theil-Sen ----------
def test_theil_sen_is_robust_to_outliers():
    x = np.arange(30.0); y = 2 * x + 1; y[5] = 500; y[20] = -300
    assert abs(theil_sen(x, y)["slope"] - 2) < 1e-9


def test_trend_withholds_without_evidence():
    d = list(range(10))
    assert trend_analysis(d, [1.0] * 10, 95)["status"].startswith("insufficient_observations")
    assert trend_analysis(list(range(20)), list(range(20)), 40)["status"].startswith("insufficient_coverage")
    flat = trend_analysis(list(range(30)), list(np.random.default_rng(0).normal(12.5, 0.05, 30)), 95, threshold=11.5)
    assert flat["days_to_threshold"] is None and any("withheld" in s for s in flat["limitations"])


def test_days_to_threshold_when_trend_is_clear_and_battery_wording():
    d = list(range(40)); v = [12.8 - 0.01 * i + 0.002 * ((i * 7) % 3) for i in d]
    r = trend_analysis(d, v, 98, threshold=12.0, kind="battery_voltage")
    assert 35 < r["days_to_threshold"] < 50 and r["days_to_threshold_range"]
    assert any("VOLTAGE trend" in s for s in r["limitations"])


# ---------- Isolation Forest ----------
@pytest.fixture(scope="module")
def synth():
    rows = anomaly.synthetic_dataset(seed=3)
    return rows, anomaly.train(rows, contamination=0.02, seed=0, dataset_origin="synthetic_generator",
                               validation_kind="synthetic")


def test_chronological_split_has_no_leakage():
    rows = [{"date": d % 50} for d in range(200)]
    tr, te = anomaly.chronological_split(rows, 0.7)
    assert max(r["date"] for r in tr) <= min(r["date"] for r in te)
    with pytest.raises(ValueError):
        anomaly.chronological_split(rows, 0.99)


def test_training_metadata_and_experimental_flag(synth):
    rows, b = synth
    m = b["metadata"]
    assert m["is_experimental"] and m["validation_kind"] == "synthetic" and m["n_train"] + m["n_test"] == len(rows)
    assert m["train_interval"][1] <= m["test_interval"][0]


def test_detects_injected_fault_with_explanations(synth):
    rows, b = synth
    faulty = next(r for r in b["test_rows"] if r["label"])
    s = anomaly.score(b, faulty)
    assert s["is_anomaly"] and s["model_is_experimental"]
    assert {c["feature"] for c in s["top_feature_deviations"]} & {"clear_sky_ratio", "peer_residual_pct"}
    ev = anomaly.evaluate(b, b["test_rows"])
    assert ev["recall"] > 0.8 and ev["false_alert_rate"] < 0.1
    assert ev["confusion_matrix"]["tp"] + ev["confusion_matrix"]["fn"] == sum(r["label"] for r in b["test_rows"])


def test_no_labels_means_no_accuracy_claim(synth):
    assert anomaly.evaluate(synth[1], None)["available"] is False


def test_drift_and_artifact_integrity(synth, tmp_path):
    rows, b = synth
    shifted = [dict(r, consumed_wh=r["consumed_wh"] + 30) for r in rows[-60:]]
    d = anomaly.drift(b, shifted)
    assert d["any_drift"] and d["features"]["consumed_wh"]["drifted"]
    info = anomaly.save(b, tmp_path, "m")
    assert anomaly.load(Path(info["path"]), info["sha256"])["features"] == b["features"]
    Path(info["path"]).write_bytes(Path(info["path"]).read_bytes() + b"x")
    with pytest.raises(ValueError):
        anomaly.load(Path(info["path"]), info["sha256"])


def test_too_few_samples_rejected():
    with pytest.raises(ValueError):
        anomaly.train(anomaly.synthetic_dataset(n_days=3), min_samples=60)


# ---------- priority ----------
def test_priority_is_itemized_bounded_and_ml_only_adds():
    base = priority_score("HIGH", 24, "medium", 1, 8, 0.7)
    with_ml = priority_score("HIGH", 24, "medium", 1, 8, 0.7, ml_anomaly_score=2.0, ml_threshold=1.0)
    assert abs(sum(base["breakdown"].values()) - base["score"]) < 0.11 and base["breakdown"]["experimental_ml"] == 0
    assert 0 < with_ml["score"] - base["score"] <= 5
    assert priority_score("CRITICAL", 1000, "high", 99, 99, 5, 99, 1)["score"] <= 100
    lowml = priority_score("HIGH", 24, "medium", 1, 8, 0.7, ml_anomaly_score=0.1, ml_threshold=1.0)
    assert lowml["score"] == base["score"]


def test_verified_critical_outranks_higher_scoring_item():
    hi = {"id": 1, "severity": "HIGH", "verification_status": "inferred", "priority": {"score": 90}}
    crit = {"id": 2, "severity": "CRITICAL", "verification_status": "user_confirmed", "priority": {"score": 60}}
    assert [x["id"] for x in rank_queue([hi, crit])] == [2, 1]


# ---------- work orders / KPIs ----------
def test_work_order_transitions_and_close_rules():
    assert check_transition("open", "assigned", "ravi") is None
    assert check_transition("open", "assigned", None) and check_transition("open", "in_progress", "r")
    assert check_transition("assigned", "verified_closed", "r")
    assert close_check("in_progress", True, None, "n") and close_check("in_progress", True, "true_fault", " ")
    assert close_check("assigned", True, "true_fault", "n") and close_check("in_progress", True, "true_fault", "fixed") is None
    assert close_check("verified_closed", True, "true_fault", "n")
    assert incident_effect("true_fault")["verification_status"] == "user_confirmed"
    assert incident_effect("false_positive")["verification_status"] == "unavailable"


def wo(uid, outcome, c, cl, rc="battery", est=None):
    return {"uid": uid, "outcome": outcome, "created_at": c * H, "closed_at": None if cl is None else cl * H,
            "root_cause": rc, "est_wh": est}


def test_kpi_math_by_hand():
    wos = [wo("A", "true_fault", 10, 14, est=100), wo("A", "true_fault", 12, 16, est=50),   # overlap 12-14 counted once
           wo("B", "true_fault", 100, 102), wo("C", "false_positive", 5, 6), wo("D", "sensor_issue", 5, 7)]
    k = compute_kpis(wos, 0, 1000 * H, pole_count=4)
    downtime = 6 + 2                                   # A: 10..16 (union), B: 100..102
    assert k["availability"] == pytest.approx(1 - downtime / 4000, abs=1e-6)
    assert k["mttr_hours"] == pytest.approx((4 + 4 + 2) / 3, abs=0.01)
    assert k["mtbf_hours"] == pytest.approx((4000 - downtime) / 3, abs=0.01)
    assert k["false_alert_rate"] == pytest.approx(0.2) and k["estimated_wh_recoverable"] == 150
    assert k["confirmed_fault_recurrence"] == 1 and k["estimated_wh_is_estimate"]


def test_kpis_refuse_without_valid_inputs():
    k = compute_kpis([wo("A", "true_fault", 10, 12)], 0, 100 * H, 2)
    assert k["mtbf_hours"] is None and "fewer than 2" in k["reasons"]["mtbf_hours"]
    k = compute_kpis([wo("A", "true_fault", 12, 10)], 0, 100 * H, 2)           # closed before created
    assert k["mttr_hours"] is None
    k = compute_kpis([], 0, 100 * H, 2)
    assert k["false_alert_rate"] is None and k["availability"] == 1.0
    assert compute_kpis([], 10, 10, 2)["availability"] is None


# ---------- firmware ----------
def test_elf_analysis_and_sha256():
    data = minimal_elf()
    r = fw.analyze(data, "x.elf")
    assert r["format"] == "elf" and r["details"]["machine"] == "Xtensa" and r["sha256"] == hashlib.sha256(data).hexdigest()
    assert any("ESP-IDF" in s for s in r["version_strings"])


def test_esp_image_header_and_app_desc():
    img = bytearray(512)
    img[0], img[1] = 0xE9, 3
    struct.pack_into("<H", img, 12, 0)
    struct.pack_into("<I", img, 32, fw.APP_DESC_MAGIC)
    img[48:48 + 5] = b"1.2.3"; img[80:80 + 6] = b"ssi-fw"; img[144:144 + 8] = b"v5.1.2-x"
    r = fw.analyze(bytes(img))
    assert r["format"] == "esp32_image" and r["details"]["chip"] == "ESP32"
    assert r["details"]["app_desc"]["version"] == "1.2.3" and r["details"]["app_desc"]["project_name"] == "ssi-fw"


def _hex_line(addr, rtype, payload):
    raw = bytes([len(payload), addr >> 8, addr & 255, rtype]) + payload
    return ":" + (raw + bytes([(-sum(raw)) & 255])).hex().upper()


def test_intel_hex_parse_and_checksum_failure():
    good = "\n".join([_hex_line(0, 0, bytes(range(16))), _hex_line(16, 0, bytes(16)), _hex_line(0, 1, b"")])
    r = fw.analyze(good.encode())
    assert r["format"] == "intel_hex" and r["details"]["data_bytes"] == 32 and r["details"]["checksums_ok"]
    bad = good.replace(good.splitlines()[0][-2:], "00", 1)
    assert not fw.analyze(bad.encode())["details"]["checksums_ok"]


def test_entropy_and_compare():
    assert fw.entropy(b"\x00" * 1000) == 0 and fw.entropy(bytes(range(256)) * 4) == pytest.approx(8.0)
    a = bytes(10000); b = bytearray(a); b[5000] = 1
    c = fw.compare(a, bytes(b))
    assert not c["identical"] and c["first_difference_offset"] == 5000 and c["differing_blocks"] == 1
    assert fw.compare(a, a)["identical"] and fw.compare(a, a + b"x")["size_delta"] == 1
    assert fw.analyze(b"plain binary")["format"] == "bin"


# ---------- backup ----------
def test_backup_is_consistent_and_verified(tmp_path):
    src = tmp_path / "live.db"
    c = sqlite3.connect(src); c.execute("pragma journal_mode=wal")
    c.execute("create table t(a)"); c.executemany("insert into t values (?)", [(i,) for i in range(500)]); c.commit()
    res = backup_database(src, tmp_path / "bk", datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert res["verified"] and res["table_counts"]["t"] == 500 and res["integrity_check"] == "ok"
    assert Path(res["path"]).name == "ssi-backup-20260101T000000Z.db"
    p = Path(res["path"]); p.write_bytes(p.read_bytes()[:2048])                    # corrupt it
    with pytest.raises(sqlite3.DatabaseError):
        verify_backup(p)
    c.close()


# ---------- reports ----------
def test_pdf_and_csv_carry_provenance():
    data = {"data_source": "virtual_twin", "generated_at": "2026-12-21 23:00 IST", "period": "2026-12-20",
            "poles": [{"uid": "TWIN-01", "zone": "North", "generated_wh": 80.2, "consumed_wh": 50.0, "net_wh": 30.2,
                       "coverage_pct": 99.0, "data_source": "virtual_twin"}],
            "incidents": [], "kpis": {"availability": None, "reasons": {"mtbf_hours": "fewer than 2 confirmed failures"},
                                      "estimated_wh_recoverable": 12.0}}
    pdf = build_fleet_pdf(data)
    assert pdf[:5] == b"%PDF-" and len(pdf) > 1500
    from pypdf import PdfReader
    import io
    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "SIMULATED DATA" in text and "TWIN-01" in text and "ESTIMATE" in text
    csv_text = build_fleet_csv(data)
    assert csv_text.splitlines()[1].startswith("virtual_twin,TWIN-01")
