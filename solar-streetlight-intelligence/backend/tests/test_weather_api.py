import httpx

from app.config import settings

API = "/api/v1"
BODY = dict(display_name="Pole", zone_name="Z1", panel_rated_w=20, battery_chemistry="lead_acid",
            battery_nominal_v=12, battery_nominal_ah=7, led_rated_w=5, latitude=9.97, longitude=76.28)


def test_status_and_sync_never_fail_the_request_when_offline(client, monkeypatch):
    client.post(f"{API}/devices", json={"uid": "P1", **BODY})
    monkeypatch.setattr(settings, "weather_url", "http://127.0.0.1:9/never")      # nothing listens here
    monkeypatch.setattr(settings, "weather_timeout_sec", 1.0)
    st = client.get(f"{API}/weather/status").json()
    assert st["enabled"] and st["zones"][0]["last_status"] == "never_synced" and st["zones"][0]["stale"]
    r = client.post(f"{API}/weather/sync", params={"force": True})
    assert r.status_code == 200 and r.json()["results"][0]["status"] == "failed"
    assert r.json()["results"][0]["error"]["category"] in ("offline", "timeout")
    assert client.get(f"{API}/weather/status").json()["zones"][0]["last_status"] in ("offline", "timeout")
