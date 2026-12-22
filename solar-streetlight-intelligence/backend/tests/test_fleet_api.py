from datetime import datetime, timedelta, timezone

from app import state

API = "/api/v1"
VT = {"data_source": "virtual_twin"}


def test_fleet_summary_and_optimizer_and_maintenance(client, factory):
    with factory() as db:
        state.runner.step_once(db, 5)
    s = client.get(f"{API}/fleet/summary", params=VT).json()
    assert s["pole_count"] == 6 and s["data_source"] == "virtual_twin" and all(p["data_source"] == "virtual_twin" for p in s["poles"])
    assert client.get(f"{API}/fleet/summary", params={"data_source": "live_esp32"}).json()["poles"][0]["connection"] == "no_data"

    plan = client.post(f"{API}/optimizer/plan", json={"uid": "TWIN-01", "soc_assumed_pct": 40}).json()
    assert plan["blackout_risk"] in ("low", "medium", "high") and plan["assumptions"] and "NOT inferred" in plan["assumption_note"]
    assert client.post(f"{API}/optimizer/plan", json={"uid": "TWIN-01", "soc_assumed_pct": 140}).status_code == 422
    assert client.post(f"{API}/optimizer/apply", json={"uid": "TWIN-01", "slots": plan["slots"]}).status_code == 422   # needs confirm
    v = client.post(f"{API}/optimizer/apply", json={"uid": "TWIN-01", "slots": plan["slots"], "confirm": True}).json()
    assert v["version"] == 1 and v["desired"]["dimming_schedule"] and not v["in_sync"]

    until = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert client.put(f"{API}/devices/TWIN-01/maintenance", json={"until": until}).json()["maintenance_until"]
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    assert client.put(f"{API}/devices/TWIN-01/maintenance", json={"until": past}).status_code == 422
    assert client.get(f"{API}/system/audit/verify").json()["valid"]
