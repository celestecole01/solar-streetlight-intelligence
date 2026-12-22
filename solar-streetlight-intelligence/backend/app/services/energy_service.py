"""Persist daily energy buckets. Each (pole, date, data_source, calculation_version) is separate:
sources are never mixed. performance_ratio and soiling_index stay NULL: without measured irradiance
the only reference is a clear-sky ESTIMATE, reported as evidence_json['clear_sky_ratio'] instead."""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EnergyRecord, SensorReading, Streetlight
from app.services.clearsky import MODEL_VERSION as CS_VERSION, clear_sky_expected_wh
from app.services.energy import EnergyPoint, integrate_energy
from app.services.weather import MODEL_NOTE as WEATHER_NOTE, weather_expected_wh
from app.services.weather_service import weather_rows

CALC_VERSION = "energy_v1"


def day_window_utc(day: date, tz_name: str | None = None) -> tuple[datetime, datetime]:
    tz = ZoneInfo(tz_name or settings.timezone)
    start = datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    return start, end


def compute_daily_energy(db: Session, sl: Streetlight, day: date, data_source: str) -> EnergyRecord:
    start, end = day_window_utc(day)
    s_naive, e_naive = start.replace(tzinfo=None), end.replace(tzinfo=None)
    rows = db.execute(select(SensorReading).where(
        SensorReading.streetlight_id == sl.id, SensorReading.data_source == data_source,
        SensorReading.recorded_at >= s_naive, SensorReading.recorded_at < e_naive
    ).order_by(SensorReading.recorded_at)).scalars().all()

    def pts(fn):
        return [EnergyPoint(r.recorded_at.replace(tzinfo=timezone.utc).timestamp(), fn(r), r.quality_flag) for r in rows]

    gap, win = float(settings.max_gap_sec), 86400.0
    gen = integrate_energy(pts(lambda r: r.solar_w), gap, win)
    con = integrate_energy(pts(lambda r: r.led_w), gap, win)
    chg = integrate_energy(pts(lambda r: 1.0 if (r.solar_w or 0) > 0.5 else 0.0), gap, win)
    run = integrate_energy(pts(lambda r: 1.0 if r.led_state else 0.0), gap, win)
    peak = max((r.solar_w for r in rows if r.solar_w is not None and r.quality_flag == "valid"), default=None)

    expected = None
    if sl.latitude is not None and sl.longitude is not None:
        expected = clear_sky_expected_wh(sl.latitude, sl.longitude, sl.panel_rated_w,
                                         start.timestamp(), end.timestamp())
    evidence = {"method": gen.method, "max_gap_sec": gap, "points_used": len(rows),
                "skipped_intervals": gen.skipped_intervals, "points_excluded": gen.points_excluded,
                "expected_basis": CS_VERSION if expected is not None else None}
    if expected and gen.coverage_pct >= 70:
        evidence["clear_sky_ratio"] = round(gen.total_wh / expected, 4)   # ESTIMATE; not a performance ratio
    wx_hours = 0
    if data_source in ("live_esp32", "csv_import"):      # simulated/sample data has its own weather: comparison would mislead
        w_wh, wx_hours = weather_expected_wh(weather_rows(db, sl.zone_name, start, end), sl.panel_rated_w,
                                             start.timestamp(), end.timestamp())
        evidence["weather_hours"] = wx_hours
        if w_wh and gen.coverage_pct >= 70:
            evidence["weather_expected_wh"] = round(w_wh, 2)
            evidence["weather_normalized_ratio"] = round(gen.total_wh / w_wh, 4)
            evidence["weather_ratio_confidence"] = "low"
    limits = list(gen.limitations) + [
        "consumed_wh counts only metered LED load; unmetered/parasitic loads are not included.",
        "expected_wh is a clear-sky estimate, not measured irradiance, so performance_ratio is not computed."]
    if "weather_normalized_ratio" in evidence:
        limits.append("weather_normalized_ratio is an ESTIMATED indicator: " + WEATHER_NOTE + " Panel tilt/azimuth are not modelled.")
    elif data_source in ("virtual_twin", "sample_fixture"):
        limits.append("Open-Meteo comparison is disabled for simulated and sample data.")
    if gen.coverage_pct < 70:
        limits.append("Data coverage below 70%; totals understate the day.")

    rec = db.execute(select(EnergyRecord).where(
        EnergyRecord.streetlight_id == sl.id, EnergyRecord.bucket_date == datetime.combine(day, time.min),
        EnergyRecord.data_source == data_source, EnergyRecord.calculation_version == CALC_VERSION)).scalar_one_or_none()
    if rec is None:
        rec = EnergyRecord(streetlight_id=sl.id, bucket_date=datetime.combine(day, time.min),
                           data_source=data_source, calculation_version=CALC_VERSION)
        db.add(rec)
    rec.generated_wh, rec.consumed_wh = gen.total_wh, con.total_wh
    rec.net_balance_wh = gen.total_wh - con.total_wh
    rec.expected_wh = expected
    rec.performance_ratio = None
    rec.soiling_index = None
    rec.charge_hours, rec.runtime_hours = chg.total_wh, run.total_wh
    rec.peak_solar_w, rec.data_coverage_pct = peak, gen.coverage_pct
    rec.verification_status = "inferred" if data_source == "live_esp32" else "unavailable"
    rec.evidence_json, rec.limitations_json = evidence, limits
    db.flush()
    return rec
