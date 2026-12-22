from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import state
from app.core.rate_limit import SlidingWindowLimiter

SAMPLE = Path(__file__).resolve().parents[2] / "sample_data" / "normal_fleet.csv"
BODY = dict(display_name="Pole", zone_name="Z1", panel_rated_w=20, battery_chemistry="lead_acid",
            battery_nominal_v=12, battery_nominal_ah=7, led_rated_w=5, latitude=9.97, longitude=76.28)


def make(client, uid="P1"):
    r = client.post("/api/v1/devices", json={"uid": uid, **BODY})
    assert r.status_code == 201, r.text
    return r.json()["api_key"]


def hdr(uid, key):
    return {"X-Device-UID": uid, "X-API-Key": key}


def reading(seq, **kw):
    t = datetime.now(timezone.utc) - timedelta(seconds=600 - 60 * seq)
    d = {"boot_id": "b1", "sequence_no": seq, "recorded_at": t.isoformat(), "solar_v": 18, "solar_i": 1,
         "solar_w": 18, "battery_v": 12.6, "led_pwm_pct": 0, "led_state": False}
    d.update(kw)
    return d


def test_device_lifecycle_and_auth(client):
    key = make(client)
    assert client.post("/api/v1/devices", json={"uid": "P1", **BODY}).status_code == 409
    assert "api_key" not in client.get("/api/v1/devices").json()[0]
    bad_key = client.post("/api/v1/ingest/readings", json={"readings": [reading(0)]}, headers=hdr("P1", "nope"))
    bad_uid = client.post("/api/v1/ingest/readings", json={"readings": [reading(0)]}, headers=hdr("NOPE", key))
    assert bad_key.status_code == bad_uid.status_code == 401 and bad_key.json() == bad_uid.json()


def test_ingest_idempotent_labelled_live_and_separate_from_other_sources(client):
    key = make(client)
    body = {"readings": [reading(i) for i in range(3)]}
    r = client.post("/api/v1/ingest/readings", json=body, headers=hdr("P1", key)).json()
    assert (r["accepted"], r["duplicates"], r["data_source"]) == (3, 0, "live_esp32")
    r2 = client.post("/api/v1/ingest/readings", json=body, headers=hdr("P1", key)).json()
    assert (r2["accepted"], r2["duplicates"]) == (0, 3)
    live = client.get("/api/v1/telemetry/latest", params={"data_source": "live_esp32"}).json()
    assert len(live["readings"]) == 1 and live["readings"][0]["data_source"] == "live_esp32"
    assert client.get("/api/v1/telemetry/latest", params={"data_source": "virtual_twin"}).json()["readings"] == []
    assert client.get("/api/v1/telemetry/latest").status_code == 422        # source is mandatory


def test_bad_inputs(client):
    key = make(client)
    h = hdr("P1", key)
    future = reading(0, recorded_at=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat())
    r = client.post("/api/v1/ingest/readings", json={"readings": [future, reading(1, battery_v=99)]}, headers=h).json()
    assert r["rejected"] == 1 and r["accepted"] == 1
    assert r["results"][1]["quality_flag"] == "sensor_fault"
    naive = reading(2, recorded_at="2026-01-01T00:00:00")
    assert client.post("/api/v1/ingest/readings", json={"readings": [naive]}, headers=h).status_code == 422
    assert client.post("/api/v1/ingest/readings", json={"readings": []}, headers=h).status_code == 422


def test_rate_limit(client):
    key = make(client)
    state.limiter = SlidingWindowLimiter(2, 60)
    codes = [client.get("/api/v1/device/shadow", headers=hdr("P1", key)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_shadow_flow(client):
    key = make(client)
    assert client.put("/api/v1/devices/P1/shadow/desired", json={"desired": {"telemetry_interval_sec": 1}}).status_code == 422
    v = client.put("/api/v1/devices/P1/shadow/desired", json={"desired": {"telemetry_interval_sec": 30}}).json()
    assert v["version"] == 1 and not v["in_sync"]
    d = client.get("/api/v1/device/shadow", headers=hdr("P1", key)).json()
    assert d["delta"] == {"telemetry_interval_sec": 30}
    r = client.post("/api/v1/device/shadow/report", json={"version": 1, "reported": {"telemetry_interval_sec": 30}},
                    headers=hdr("P1", key)).json()
    assert r["in_sync"]


def test_csv_import_keeps_sample_label_and_is_idempotent(client):
    make(client, "SAMPLE-P1")
    for expect in (1440, 0):
        with SAMPLE.open("rb") as f:
            r = client.post("/api/v1/import/csv", files={"file": ("normal_fleet.csv", f, "text/csv")}).json()
        assert r["data_source"] == "sample_fixture"
        assert r["devices"]["SAMPLE-P1"]["accepted"] == expect
        assert r["devices"]["SAMPLE-P2"]["status"] == "skipped"
    assert len(client.get("/api/v1/telemetry/latest", params={"data_source": "sample_fixture"}).json()["readings"]) == 1


def test_energy_endpoint_matches_hand_calculation(client):
    make(client)
    base = datetime(2026, 3, 10, 6, 0, tzinfo=timezone.utc)          # 11:30 IST, same IST day
    lines = ["recorded_at,solar_w,solar_v,solar_i,battery_v"]
    lines += [f"{(base + timedelta(seconds=60 * i)).isoformat()},10.0,20.0,0.5,12.5" for i in range(61)]
    r = client.post("/api/v1/import/csv", params={"default_uid": "P1"},
                    files={"file": ("e.csv", "\n".join(lines).encode(), "text/csv")}).json()
    assert r["data_source"] == "csv_import" and r["devices"]["P1"]["accepted"] == 61
    e = client.get("/api/v1/devices/P1/energy/daily", params={"day": "2026-03-10", "data_source": "csv_import"}).json()
    assert abs(e["generated_wh"] - 10.0) < 0.01 and e["performance_ratio"] is None
    assert e["data_source"] == "csv_import" and e["limitations"]
    live = client.get("/api/v1/devices/P1/energy/daily", params={"day": "2026-03-10", "data_source": "live_esp32"}).json()
    assert live["generated_wh"] == 0.0                                    # sources never mixed


def test_simulator_via_runner_writes_only_virtual_twin(client, factory):
    from app.api.v1 import simulator  # noqa: F401
    with factory() as db:
        out = state.runner.step_once(db, 30)
    assert out["accepted"] == 6 * 30
    assert len(client.get("/api/v1/telemetry/latest", params={"data_source": "virtual_twin"}).json()["readings"]) == 6
    assert client.get("/api/v1/telemetry/latest", params={"data_source": "live_esp32"}).json()["readings"] == []
    assert client.post("/api/v1/simulator/speed", json={"speed": 7}).status_code == 422
    assert client.post("/api/v1/simulator/faults", json={"uid": "TWIN-01", "fault_type": "bogus"}).status_code == 422
    st = client.post("/api/v1/simulator/faults", json={"uid": "TWIN-01", "fault_type": "panel_soiling"}).json()
    assert st["injected_faults"][0]["fault_type"] == "panel_soiling"


def test_audit_chain_detects_tampering(client, db, factory):
    from app.core.audit import verify_chain
    from app.models import AuditLog
    make(client, "A1"); make(client, "A2")
    with factory() as s:
        assert verify_chain(s)["valid"]
        row = s.get(AuditLog, 1)
        row.target_id = "tampered"
        s.commit()
        assert not verify_chain(s)["valid"]


def test_hostile_numbers_are_rejected_before_they_reach_sqlite(client):
    key = make(client)
    h = hdr("P1", key)
    huge = reading(0, sequence_no=10**30)
    assert client.post("/api/v1/ingest/readings", json={"readings": [huge]}, headers=h).status_code == 422
    assert client.post("/api/v1/ingest/readings", json={"readings": [reading(0, rssi_dbm=10**9)]}, headers=h).status_code == 422
    old = reading(0, recorded_at="1999-01-01T00:00:00+00:00")
    r = client.post("/api/v1/ingest/readings", json={"readings": [old, reading(1)]}, headers=h).json()
    assert r["rejected"] == 1 and r["accepted"] == 1


def test_oversized_and_chunked_bodies_are_refused(client):
    key = make(client)
    big = b'{"readings":[' + b"0," * 400_000 + b"0]}"
    r = client.post("/api/v1/ingest/readings", content=big, headers={**hdr("P1", key), "Content-Type": "application/json"})
    assert r.status_code == 413
