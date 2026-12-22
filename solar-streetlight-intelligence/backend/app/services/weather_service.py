"""Open-Meteo cache in SQLite (table weather_irradiance). Never raises for network problems: every outcome is a
status dict, and stored data keeps working offline. DB code (needs SQLAlchemy)."""
from datetime import datetime, timedelta, timezone

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.base import utcnow
from app.models import Streetlight, SystemSetting, WeatherIrradiance
from app.services.weather import MODEL_NOTE, SOURCE_NAME, WeatherError, fetch_open_meteo

STALE_AFTER_S = 6 * 3600
FAILURE_BACKOFF_S = 300
log = logging.getLogger(__name__)
METHOD = "open_meteo_forecast_api"


def _naive(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).replace(tzinfo=None)


def _epoch(dt: datetime) -> float:
    return dt.replace(tzinfo=timezone.utc).timestamp()


def zones(db: Session) -> dict[str, tuple[float, float]]:
    out: dict[str, list[tuple[float, float]]] = {}
    for sl in db.execute(select(Streetlight)).scalars():
        if sl.latitude is not None and sl.longitude is not None:
            out.setdefault(sl.zone_name, []).append((sl.latitude, sl.longitude))
    return {z: (sum(a for a, _ in v) / len(v), sum(b for _, b in v) / len(v)) for z, v in out.items()}


def _state(db: Session, zone: str) -> dict:
    row = db.get(SystemSetting, f"weather_sync:{zone}")
    return dict(row.value_json) if row else {}


def _save_state(db: Session, zone: str, st: dict) -> None:
    row = db.get(SystemSetting, f"weather_sync:{zone}")
    if row is None:
        db.add(SystemSetting(key=f"weather_sync:{zone}", value_json=st))
    else:
        row.value_json = st
    db.flush()


def _age(st: dict, now: datetime) -> float | None:
    ts = st.get("last_success")
    return None if not ts else now.timestamp() - datetime.fromisoformat(ts).timestamp()


def sync_zone(db: Session, zone: str, now: datetime | None = None, client: httpx.Client | None = None, force: bool = False,
              past_days: int = 2, forecast_days: int = 2) -> dict:
    now = now or utcnow()
    if not settings.weather_enabled:
        return {"zone": zone, "status": "disabled", "message": "Open-Meteo sync is disabled (SSI_WEATHER_ENABLED=false)"}
    center = zones(db).get(zone)
    if center is None:
        return {"zone": zone, "status": "no_coordinates", "message": "no pole in this zone has latitude/longitude"}
    st = _state(db, zone)
    age = _age(st, now)
    if not force and age is not None and age < settings.weather_ttl_sec:
        return {"zone": zone, "status": "cached", "cache_age_s": int(age), "message": "cache is fresh; no request made"}
    nb = st.get("retry_not_before")
    if not force and nb is not None and now.timestamp() < nb:        # inside a back-off window (a forced sync skips this check)
        return {"zone": zone, "status": "backoff", "retry_in_s": int(nb - now.timestamp()),
                "error": st.get("last_error"), "cache_age_s": None if age is None else int(age)}
    st["last_attempt"] = now.isoformat()
    try:
        try:
            parsed = fetch_open_meteo(center[0], center[1], past_days, forecast_days, settings.weather_timeout_sec,
                                      settings.weather_url, client)
        except WeatherError:
            raise
        except Exception as exc:                          # a bug, not a network condition: log it loudly, still degrade gracefully
            log.exception("unexpected error in Open-Meteo sync")
            raise WeatherError("internal_error", f"{type(exc).__name__}: {exc}") from exc
    except WeatherError as e:
        # Back-off deadline = now + max(default, server Retry-After). An earlier, longer deadline is never shortened by a
        # later failure, so a forced retry that gets no Retry-After cannot erase what the server already asked for.
        deadline = now.timestamp() + max(FAILURE_BACKOFF_S, e.retry_after_s or 0)
        deadline = max(deadline, st.get("retry_not_before") or 0)
        st.update(last_status=e.category, last_error={"category": e.category, "message": e.message},
                  retry_after_s=e.retry_after_s, retry_not_before=deadline)
        _save_state(db, zone, st)
        have = db.execute(select(WeatherIrradiance.id).where(WeatherIrradiance.zone_name == zone,
                          WeatherIrradiance.source == SOURCE_NAME).limit(1)).first() is not None
        return {"zone": zone, "status": "offline_using_cache" if have else "failed", "error": st["last_error"], "retry_after_s": e.retry_after_s,
                "cache_age_s": None if age is None else int(age), "stale": age is None or age > STALE_AFTER_S}
    lo, hi = parsed.hours[0].t, parsed.hours[-1].t
    existing = {r.recorded_hour_utc: r for r in db.execute(select(WeatherIrradiance).where(
        WeatherIrradiance.zone_name == zone, WeatherIrradiance.source == SOURCE_NAME,
        WeatherIrradiance.recorded_hour_utc >= _naive(lo), WeatherIrradiance.recorded_hour_utc <= _naive(hi))).scalars()}
    evidence = {"fetched_at": now.isoformat(), "grid": {k: parsed.meta.get(k) for k in ("latitude", "longitude", "elevation")},
                "radiation_semantics": "preceding_hour_mean_ending_at_timestamp", "requested_center": list(center)}
    for h in parsed.hours:
        key = _naive(h.t)
        row = existing.get(key)
        if row is None:
            row = WeatherIrradiance(zone_name=zone, recorded_hour_utc=key, source=SOURCE_NAME)
            db.add(row)
        row.ghi_wm2, row.direct_radiation_wm2, row.cloud_cover_pct, row.ambient_temp_c = h.ghi, h.direct, h.cloud, h.temp
        row.acquisition_method, row.verification_status = METHOD, "inferred"
        row.evidence_json, row.limitations_json = evidence, [MODEL_NOTE]
    st.update(last_success=now.isoformat(), last_status="synced", last_error=None, retry_after_s=None, retry_not_before=None, rejected_values=parsed.rejected_values)
    _save_state(db, zone, st)
    return {"zone": zone, "status": "synced", "hours_stored": len(parsed.hours), "rejected_values": parsed.rejected_values,
            "first_hour_utc": _naive(lo).isoformat() + "Z", "last_hour_utc": _naive(hi).isoformat() + "Z"}


def sync_all(db: Session, **kw) -> list[dict]:
    return [sync_zone(db, z, **kw) for z in sorted(zones(db))]


def weather_rows(db: Session, zone: str, start: datetime, end: datetime) -> list[tuple[int, float | None]]:
    """(epoch_end_of_hour, ghi) for hours in (start, end]. Offline-safe: reads the cache only."""
    s, e = start.astimezone(timezone.utc).replace(tzinfo=None), end.astimezone(timezone.utc).replace(tzinfo=None)
    q = select(WeatherIrradiance).where(WeatherIrradiance.zone_name == zone, WeatherIrradiance.source == SOURCE_NAME,
                                        WeatherIrradiance.recorded_hour_utc > s, WeatherIrradiance.recorded_hour_utc <= e)
    return [(int(_epoch(r.recorded_hour_utc)), r.ghi_wm2) for r in db.execute(q).scalars()]


def status(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    out = []
    for zone, (lat, lon) in sorted(zones(db).items()):
        rows = db.execute(select(WeatherIrradiance).where(WeatherIrradiance.zone_name == zone, WeatherIrradiance.source == SOURCE_NAME)
                          .order_by(WeatherIrradiance.recorded_hour_utc)).scalars().all()
        st = _state(db, zone)
        age = _age(st, now)
        out.append({"zone": zone, "latitude": round(lat, 4), "longitude": round(lon, 4), "hours_cached": len(rows),
                    "first_hour_utc": rows[0].recorded_hour_utc.isoformat() + "Z" if rows else None,
                    "last_hour_utc": rows[-1].recorded_hour_utc.isoformat() + "Z" if rows else None,
                    "last_success": st.get("last_success"), "cache_age_s": None if age is None else int(age),
                    "stale": age is None or age > STALE_AFTER_S, "last_status": st.get("last_status", "never_synced"),
                    "last_error": st.get("last_error")})
    return {"enabled": settings.weather_enabled, "ttl_sec": settings.weather_ttl_sec, "zones": out,
            "attribution": "Weather data by Open-Meteo.com (CC BY 4.0), free API for non-commercial use.",
            "note": MODEL_NOTE}
