"""Offline astronomical solar estimator (spec 5.13). ESTIMATE ONLY.

Solar position: NOAA/Spencer low-precision formulas (~0.1 deg class accuracy is not claimed).
Clear-sky GHI: Haurwitz model, GHI = 1098 * cos(z) * exp(-0.057 / cos(z)).
It knows nothing about actual clouds, aerosols or measured irradiance.
"""
import math
from datetime import datetime, timezone

MODEL_VERSION = "clearsky_haurwitz_v1"
ASSUMPTIONS = ["Haurwitz clear-sky model; no clouds, aerosols or terrain.",
               "Horizontal irradiance (GHI); not exact panel-plane irradiance."]


def solar_position(lat_deg: float, lon_deg: float, when: datetime) -> tuple[float, float]:
    """Return (elevation_deg, azimuth_deg_from_north_clockwise) for an aware or UTC-naive datetime."""
    t = when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc)
    doy = t.timetuple().tm_yday
    hours = t.hour + t.minute / 60 + t.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hours - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = hours * 60 + eqt + 4 * lon_deg
    ha = math.radians(tst / 4 - 180)
    lat = math.radians(lat_deg)
    cosz = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(ha)
    cosz = max(-1.0, min(1.0, cosz))
    elevation = 90 - math.degrees(math.acos(cosz))
    az_south = math.atan2(math.sin(ha), math.cos(ha) * math.sin(lat) - math.tan(decl) * math.cos(lat))
    return elevation, (math.degrees(az_south) + 180) % 360


def clear_sky_ghi(elevation_deg: float) -> float:
    if elevation_deg <= 0:
        return 0.0
    cosz = math.sin(math.radians(elevation_deg))
    return max(0.0, 1098.0 * cosz * math.exp(-0.057 / cosz))


def plane_of_array_estimate(ghi: float, elevation_deg: float, azimuth_deg: float,
                            tilt_deg: float, panel_azimuth_deg: float) -> float:
    """Crude POA estimate: scales GHI by cos(incidence)/sin(elevation), capped at 1.3x. Documented simplification."""
    if elevation_deg <= 0 or ghi <= 0:
        return 0.0
    el, tilt = math.radians(elevation_deg), math.radians(tilt_deg)
    cos_inc = (math.sin(el) * math.cos(tilt)
               + math.cos(el) * math.sin(tilt) * math.cos(math.radians(azimuth_deg - panel_azimuth_deg)))
    ratio = max(0.0, cos_inc) / max(math.sin(el), 0.1)
    return ghi * min(ratio, 1.3)


def estimate(lat: float, lon: float, when: datetime) -> dict:
    el, az = solar_position(lat, lon, when)
    return {"elevation_deg": el, "azimuth_deg": az, "ghi_wm2": clear_sky_ghi(el),
            "verification_status": "inferred", "model_version": MODEL_VERSION, "limitations": ASSUMPTIONS}


def clear_sky_expected_wh(lat: float, lon: float, panel_rated_w: float, start_epoch: float, end_epoch: float,
                          step_s: int = 300, system_efficiency: float = 0.9) -> float:
    """Clear-sky ESTIMATE of one panel's energy over a window (horizontal GHI, no clouds, no soiling)."""
    wh, t = 0.0, start_epoch
    while t < end_epoch:
        ghi = clear_sky_ghi(solar_position(lat, lon, datetime.fromtimestamp(t, tz=timezone.utc))[0])
        wh += panel_rated_w * ghi / 1000.0 * system_efficiency * min(step_s, end_epoch - t) / 3600.0
        t += step_s
    return wh
