"""Optional Open-Meteo client (pure: no database). The platform works fully without it.

Verified against https://open-meteo.com/en/docs: endpoint /v1/forecast, hourly variables shortwave_radiation (GHI),
direct_radiation, cloud_cover, temperature_2m; `timeformat=unixtime` returns UTC epoch seconds; `past_days` 0-92 and
`forecast_days` 0-16. IMPORTANT: shortwave/direct radiation are the mean of the PRECEDING hour, so a value stamped T
describes [T-1h, T]. Values are model output (not measurements) and are GHI on a horizontal plane, not panel-plane."""
import math
import time
from email.utils import parsedate_to_datetime
from dataclasses import dataclass, field

import httpx

DEFAULT_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = ("shortwave_radiation", "direct_radiation", "cloud_cover", "temperature_2m")
BOUNDS = {"shortwave_radiation": (0.0, 1500.0), "direct_radiation": (0.0, 1500.0),
          "cloud_cover": (0.0, 100.0), "temperature_2m": (-60.0, 60.0)}
SOURCE_NAME = "open_meteo"
MAX_REJECTED_FRACTION = 0.25
MAX_RETRY_AFTER_S = 3600          # never let a server (or a proxy) park the integration for longer than an hour
MODEL_NOTE = ("Open-Meteo model data (non-commercial free API). Radiation values are preceding-hour means of GHI on a "
              "horizontal plane; they are estimates, not measured irradiance and not panel-plane irradiance.")


class WeatherError(Exception):
    """category: offline | timeout | rate_limited | http_error | invalid_response | schema_changed | invalid_config"""
    def __init__(self, category: str, message: str, retry_after_s: int | None = None):
        super().__init__(message)
        self.category, self.message, self.retry_after_s = category, message, retry_after_s


@dataclass(frozen=True)
class WeatherHour:
    t: int                       # epoch seconds UTC; end of the averaging hour for radiation
    ghi: float | None
    direct: float | None
    cloud: float | None
    temp: float | None


@dataclass
class ParsedWeather:
    hours: list[WeatherHour]
    meta: dict = field(default_factory=dict)
    rejected_values: int = 0


def parse_retry_after(value: str | None, now_epoch: float | None = None) -> int | None:
    """RFC 9110 Retry-After: delta-seconds or an HTTP-date. Returns whole seconds clamped to 0..MAX_RETRY_AFTER_S, or None."""
    if not value:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        secs = int(value)
    else:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError):
            return None
        if when.tzinfo is None:
            return None
        secs = math.ceil(when.timestamp() - (time.time() if now_epoch is None else now_epoch))
    return max(0, min(secs, MAX_RETRY_AFTER_S))


def build_params(lat: float, lon: float, past_days: int = 2, forecast_days: int = 2) -> dict:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("latitude/longitude out of range")
    if not (0 <= past_days <= 92 and 0 <= forecast_days <= 16 and past_days + forecast_days > 0):
        raise ValueError("past_days must be 0-92 and forecast_days 0-16")
    return {"latitude": round(lat, 4), "longitude": round(lon, 4), "hourly": ",".join(HOURLY),
            "timeformat": "unixtime", "timezone": "GMT", "past_days": past_days, "forecast_days": forecast_days}


def _num(v, lo: float, hi: float):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < lo or v > hi:
        return None
    return float(v)


def parse_response(payload) -> ParsedWeather:
    if not isinstance(payload, dict):
        raise WeatherError("invalid_response", "response is not a JSON object")
    if payload.get("error"):
        raise WeatherError("http_error", f"API error: {payload.get('reason', 'unknown')}")
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
        raise WeatherError("schema_changed", "response has no hourly.time array")
    times = hourly["time"]
    if "shortwave_radiation" not in hourly:
        raise WeatherError("schema_changed", "response lacks shortwave_radiation")
    units = payload.get("hourly_units") or {}
    if units.get("shortwave_radiation") not in (None, "W/m²", "W/m2"):
        raise WeatherError("schema_changed", f"unexpected radiation unit {units.get('shortwave_radiation')!r}")
    cols = {}
    for name in HOURLY:
        arr = hourly.get(name)
        if arr is None:
            cols[name] = [None] * len(times)
        elif not isinstance(arr, list) or len(arr) != len(times):
            raise WeatherError("invalid_response", f"{name} length does not match time length")
        else:
            cols[name] = arr
    if not times:
        raise WeatherError("invalid_response", "hourly.time is empty")
    out, rejected, seen = [], 0, set()
    for i, t in enumerate(times):
        if isinstance(t, float) and t.is_integer():
            t = int(t)
        if isinstance(t, bool) or not isinstance(t, int):
            raise WeatherError("invalid_response", "time values must be unix seconds (integers)")
        if t in seen:
            continue
        seen.add(t)
        vals = {}
        for name in HOURLY:
            raw = cols[name][i]
            v = _num(raw, *BOUNDS[name])
            if raw is not None and v is None:
                rejected += 1
            vals[name] = v
        out.append(WeatherHour(t, vals["shortwave_radiation"], vals["direct_radiation"], vals["cloud_cover"], vals["temperature_2m"]))
    sw_cells = [v for v in cols["shortwave_radiation"] if v is not None]
    sw_bad = sum(1 for v in sw_cells if _num(v, *BOUNDS["shortwave_radiation"]) is None)
    if not any(h.ghi is not None for h in out):
        raise WeatherError("invalid_response", "no usable shortwave_radiation values in the response")
    if sw_cells and sw_bad / len(sw_cells) > MAX_REJECTED_FRACTION:
        raise WeatherError("schema_changed", f"{sw_bad} of {len(sw_cells)} radiation values are outside plausible bounds; units or scale may have changed")
    meta = {k: payload.get(k) for k in ("latitude", "longitude", "elevation", "utc_offset_seconds", "timezone")}
    return ParsedWeather(sorted(out, key=lambda h: h.t), meta, rejected)


def fetch_open_meteo(lat: float, lon: float, past_days: int = 2, forecast_days: int = 2, timeout_s: float = 8.0,
                     base_url: str = DEFAULT_URL, client: httpx.Client | None = None) -> ParsedWeather:
    """Every failure is raised as WeatherError with a category; nothing else escapes."""
    try:
        params = build_params(lat, lon, past_days, forecast_days)
    except ValueError as e:
        raise WeatherError("invalid_config", str(e)) from e
    own = client is None
    client = client or httpx.Client(timeout=timeout_s, headers={"User-Agent": "solar-streetlight-intelligence/0.1"})
    try:
        r = client.get(base_url, params=params)
    except httpx.TimeoutException as e:                       # must precede TransportError (it is a subclass)
        raise WeatherError("timeout", f"request timed out after {timeout_s}s") from e
    except httpx.TransportError as e:                         # connect, DNS, read/write, protocol errors
        raise WeatherError("offline", f"network unavailable: {type(e).__name__}") from e
    except httpx.InvalidURL as e:
        raise WeatherError("invalid_config", f"weather URL is invalid: {e}") from e
    except httpx.RequestError as e:                           # redirect loops, decoding failures, anything else from httpx
        raise WeatherError("invalid_response", f"{type(e).__name__}: {e}") from e
    finally:
        if own:
            client.close()
    retry = parse_retry_after(r.headers.get("retry-after"))
    if r.status_code == 429:
        raise WeatherError("rate_limited", "Open-Meteo rate limit reached" + (f"; server asked to wait {retry}s" if retry is not None else ""), retry)
    if 300 <= r.status_code < 400:
        raise WeatherError("http_error", f"unexpected redirect (HTTP {r.status_code}); a captive portal or proxy may be intercepting")
    if r.status_code >= 500:
        raise WeatherError("http_error", f"HTTP {r.status_code}: Open-Meteo or an intermediate proxy is failing",
                           retry if r.status_code == 503 else None)
    try:
        data = r.json()
    except ValueError as e:
        raise WeatherError("invalid_response", f"HTTP {r.status_code}: body is not JSON") from e
    if r.status_code >= 400:
        reason = data.get("reason") if isinstance(data, dict) else None
        raise WeatherError("http_error", f"HTTP {r.status_code}: {reason or 'request rejected'}")
    return parse_response(data)


def weather_expected_wh(hours: list[tuple[int, float | None]], rated_w: float, start_epoch: float, end_epoch: float,
                        system_efficiency: float = 0.9, min_hours: int = 20) -> tuple[float | None, int]:
    """Expected Wh over (start, end] from preceding-hour GHI means: sum(rated * ghi/1000 * eff * 1 h).
    Returns (None, n) unless at least `min_hours` hourly GHI values cover the window. HORIZONTAL GHI estimate only."""
    vals = [g for t, g in hours if start_epoch < t <= end_epoch and g is not None]
    if len(vals) < min_hours:
        return None, len(vals)
    return sum(rated_w * g / 1000.0 * system_efficiency for g in vals), len(vals)
