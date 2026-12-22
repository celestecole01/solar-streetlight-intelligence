"""Open-Meteo cache and energy integration. Requires SQLAlchemy (run on the project machine)."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.config import settings
from app.models import Streetlight, WeatherIrradiance
from app.services import weather_service as ws
from app.services.energy_service import compute_daily_energy, day_window_utc
from app.services.ingestion import ingest_readings

DAY = datetime(2026, 3, 10).date()


def pole(db, uid="P1", zone="Z1", lat=9.97, lon=76.28):
    sl = Streetlight(uid=uid, display_name=uid, zone_name=zone, latitude=lat, longitude=lon, panel_rated_w=20,
                     battery_chemistry="lead_acid", battery_nominal_v=12, battery_nominal_ah=7, led_rated_w=5)
    db.add(sl); db.commit(); return sl


def mock(ghi=500.0, calls=None, fail=None):
    start, _ = day_window_utc(DAY)
    t0 = int(start.timestamp())
    body = {"latitude": 10.0, "longitude": 76.25, "elevation": 5.0, "hourly_units": {"shortwave_radiation": "W/m²"},
            "hourly": {"time": [t0 + 3600 * i for i in range(1, 25)], "shortwave_radiation": [ghi] * 24,
                       "direct_radiation": [ghi / 2] * 24, "cloud_cover": [30] * 24, "temperature_2m": [29.0] * 24}}
    def handler(req):
        if calls is not None:
            calls.append(req.url)
        if fail:
            raise fail
        return httpx.Response(200, json=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_sync_stores_rows_then_uses_cache_without_a_request(db):
    pole(db)
    calls = []
    r1 = ws.sync_zone(db, "Z1", client=mock(calls=calls)); db.commit()
    assert r1["status"] == "synced" and r1["hours_stored"] == 24 and len(calls) == 1
    row = db.execute(select(WeatherIrradiance)).scalars().first()
    assert row.source == "open_meteo" and row.verification_status == "inferred" and row.limitations_json
    r2 = ws.sync_zone(db, "Z1", client=mock(calls=calls))
    assert r2["status"] == "cached" and len(calls) == 1
    assert ws.sync_zone(db, "Z1", client=mock(calls=calls), force=True)["status"] == "synced" and len(calls) == 2
    assert db.execute(select(WeatherIrradiance)).scalars().all().__len__() == 24      # upsert, no duplicates


def test_offline_failure_modes(db):
    pole(db)
    r = ws.sync_zone(db, "Z1", client=mock(fail=httpx.ConnectError("down")))
    assert r["status"] == "failed" and r["error"]["category"] == "offline"
    ws.sync_zone(db, "Z1", client=mock(), force=True); db.commit()
    r = ws.sync_zone(db, "Z1", client=mock(fail=httpx.ReadTimeout("slow")), force=True)
    assert r["status"] == "offline_using_cache" and r["error"]["category"] == "timeout"
    st = ws.status(db)["zones"][0]
    assert st["hours_cached"] == 24 and st["last_status"] == "timeout" and "Open-Meteo" in ws.status(db)["attribution"]


def test_no_coordinates_and_disabled(db, monkeypatch):
    sl = pole(db); sl.latitude = sl.longitude = None; db.commit()
    assert ws.sync_zone(db, "Z1", client=mock())["status"] == "no_coordinates"
    monkeypatch.setattr(settings, "weather_enabled", False)
    assert ws.sync_zone(db, "Z1", client=mock())["status"] == "disabled"


def day_readings(w=10.0):
    start, _ = day_window_utc(DAY)
    return [{"boot_id": "b", "sequence_no": i, "recorded_at": start + timedelta(seconds=60 * i), "solar_w": w, "solar_v": 20.0,
             "solar_i": w / 20.0, "battery_v": 12.5} for i in range(1440)]


def test_energy_gets_weather_normalized_estimate_for_real_sources_only(db):
    sl = pole(db)
    ws.sync_zone(db, "Z1", client=mock(ghi=500.0)); db.commit()
    for source in ("csv_import", "virtual_twin"):
        ingest_readings(db, sl, day_readings(), source, now=datetime(2026, 3, 11, tzinfo=timezone.utc))
    db.commit()
    real = compute_daily_energy(db, sl, DAY, "csv_import")
    expected = 20 * 0.5 * 0.9 * 24                                     # 216 Wh from the cached GHI
    assert real.evidence_json["weather_expected_wh"] == pytest.approx(expected, abs=0.1)
    assert real.evidence_json["weather_normalized_ratio"] == pytest.approx(real.generated_wh / expected, abs=1e-3)
    assert real.evidence_json["weather_ratio_confidence"] == "low" and real.performance_ratio is None
    assert any("ESTIMATED" in s for s in real.limitations_json)
    sim = compute_daily_energy(db, sl, DAY, "virtual_twin")
    assert "weather_normalized_ratio" not in sim.evidence_json
    assert any("disabled for simulated" in s for s in sim.limitations_json)


def test_energy_works_with_no_weather_cache(db):
    sl = pole(db)
    ingest_readings(db, sl, day_readings(), "csv_import", now=datetime(2026, 3, 11, tzinfo=timezone.utc)); db.commit()
    rec = compute_daily_energy(db, sl, DAY, "csv_import")
    assert rec.generated_wh == pytest.approx(240.0, abs=0.5) and "weather_normalized_ratio" not in rec.evidence_json


def test_failures_back_off_unless_forced_and_bugs_are_surfaced(db, monkeypatch):
    pole(db)
    calls = []
    first = ws.sync_zone(db, "Z1", client=mock(calls=calls, fail=httpx.ConnectError("down")))
    assert first["status"] == "failed" and len(calls) == 1
    again = ws.sync_zone(db, "Z1", client=mock(calls=calls))                       # inside the back-off window: no request
    assert again["status"] == "backoff" and again["retry_in_s"] > 0 and len(calls) == 1
    assert ws.sync_zone(db, "Z1", client=mock(calls=calls), force=True)["status"] == "synced"      # force bypasses it
    monkeypatch.setattr(ws, "fetch_open_meteo", lambda *a, **k: (_ for _ in ()).throw(KeyError("bug")))
    r = ws.sync_zone(db, "Z1", force=True)
    assert r["status"] in ("failed", "offline_using_cache") and r["error"]["category"] == "internal_error"


def test_backoff_window_follows_server_retry_after(db):
    pole(db)
    t0 = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
    def limited(req):
        return httpx.Response(429, headers={"retry-after": "1800"}, json={})
    c = httpx.Client(transport=httpx.MockTransport(limited))
    assert ws.sync_zone(db, "Z1", now=t0, client=c)["retry_after_s"] == 1800
    inside_default = ws.sync_zone(db, "Z1", now=t0 + timedelta(seconds=600), client=mock())      # past 300 s, inside 1800 s
    assert inside_default["status"] == "backoff" and inside_default["retry_in_s"] == 1200
    assert ws.sync_zone(db, "Z1", now=t0 + timedelta(seconds=1801), client=mock())["status"] == "synced"
    assert ws.sync_zone(db, "Z1", now=t0 + timedelta(seconds=1802), client=c, force=True)["status"] == "offline_using_cache"      # force ignores back-off; cache still serves


def test_forced_retry_cannot_shorten_an_earlier_retry_after(db):
    pole(db)
    t0 = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
    limited = lambda hdr: httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(429, headers=hdr, json={})))
    ws.sync_zone(db, "Z1", now=t0, client=limited({"retry-after": "1800"}))
    ws.sync_zone(db, "Z1", now=t0 + timedelta(seconds=600), client=limited({}), force=True)      # forced, 429 without header
    r = ws.sync_zone(db, "Z1", now=t0 + timedelta(seconds=700), client=mock())
    assert r["status"] == "backoff" and r["retry_in_s"] == 1100                                   # still t0 + 1800, not t0+600+300
    assert ws.sync_zone(db, "Z1", now=t0 + timedelta(seconds=1801), client=mock())["status"] == "synced"
