# Optional Open-Meteo integration

Optional and offline-safe: with it disabled, unreachable or never synced, every other feature behaves exactly as before.

**API used** (checked against https://open-meteo.com/en/docs): `GET https://api.open-meteo.com/v1/forecast` with
`hourly=shortwave_radiation,direct_radiation,cloud_cover,temperature_2m`, `timeformat=unixtime`, `timezone=GMT`,
`past_days` (0-92), `forecast_days` (0-16). Free for non-commercial use; attribution: Open-Meteo.com (CC BY 4.0).
Re-check the parameters before relying on this in a new season; the parser rejects changed schemas instead of guessing.

**Semantics that matter**
- Radiation values are the mean of the **preceding** hour: a value stamped T covers [T-1h, T]. Stored as received (`recorded_hour_utc` = T).
- `shortwave_radiation` is GHI on a **horizontal** plane from a weather model. It is neither measured irradiance nor panel-plane irradiance.

**Behaviour**
- One request per zone (centroid of its poles), cached in `weather_irradiance` (source `open_meteo`, verification `inferred`).
- No request is made while the cache is younger than `SSI_WEATHER_TTL_SEC` (default 3 h) unless forced.
- Failures are classified and returned as data, never as a server error:

| Category | Meaning |
|---|---|
| `timeout` | Request timed out (checked before `offline` because timeouts are a kind of transport error) |
| `offline` | Connect, DNS, protocol or other transport failure |
| `rate_limited` | HTTP 429 (Retry-After is quoted when sent) |
| `http_error` | Any 5xx, any redirect (captive portal or proxy), or a 4xx with a JSON reason. Status is checked before the body, so an HTML 502 is `http_error` |
| `invalid_response` | HTTP 200 with a non-JSON body, mismatched array lengths, non-integer times, empty or all-null data, redirect loops, decoding errors |
| `schema_changed` | Missing `hourly`/`time`/`shortwave_radiation`, changed radiation unit, or more than 25 % of radiation values implausible |
| `invalid_config` | Bad coordinates or an invalid weather URL |
| `internal_error` | An unexpected exception (a bug); logged with a traceback and still returned as a status |

After any failure the next non-forced sync returns `backoff` instead of calling the API. The window is 5 minutes, or the server's `Retry-After` (seconds or HTTP-date, sent with 429 or 503) when that is longer, capped at 1 hour. The deadline is stored (`retry_not_before`) and a later failure can only extend it, never shorten it. A forced sync bypasses the check, but disabled and no-coordinates states still apply. Cached rows keep being used and are flagged stale after 6 h.
- Values outside plausible bounds are dropped individually and counted; arrays of unequal length reject the whole response.
- Endpoints: `GET /api/v1/weather/status`, `POST /api/v1/weather/sync?zone=&force=` (admin).

**How it is used**
Daily energy for `live_esp32` and `csv_import` data gets `evidence.weather_expected_wh` and `evidence.weather_normalized_ratio`
(generated Wh / sum of rated W x GHI/1000 x 0.9) when at least 20 hourly values and 70 % telemetry coverage exist.
It is labelled an **estimated indicator with low confidence**; `performance_ratio` and `soiling_index` stay unset because panel
tilt/azimuth and plane-of-array irradiance are not available. It is deliberately disabled for `virtual_twin` and `sample_fixture`
data, whose weather is simulated and unrelated to the real weather.
Diagnostic rules still use the clear-sky estimate plus peer comparison; they do not depend on the network.
