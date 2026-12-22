import json
import httpx
import pytest

from app.services.weather import (WeatherError, build_params, fetch_open_meteo, parse_response, weather_expected_wh)

T0 = 1_781_913_600


def payload(n=24, **over):
    p = {"latitude": 10.0, "longitude": 76.25, "elevation": 12.0, "utc_offset_seconds": 0, "timezone": "GMT",
         "hourly_units": {"shortwave_radiation": "W/m²", "cloud_cover": "%"},
         "hourly": {"time": [T0 + 3600 * i for i in range(n)],
                    "shortwave_radiation": [float(i * 10) for i in range(n)], "direct_radiation": [float(i * 5) for i in range(n)],
                    "cloud_cover": [50] * n, "temperature_2m": [28.5] * n}}
    p["hourly"].update(over)
    return p


def test_build_params_matches_documented_api():
    p = build_params(9.97, 76.28, 2, 1)
    assert p["hourly"] == "shortwave_radiation,direct_radiation,cloud_cover,temperature_2m"
    assert p["timeformat"] == "unixtime" and p["timezone"] == "GMT" and p["past_days"] == 2 and p["forecast_days"] == 1
    for bad in [(91, 0, 1, 1), (0, 181, 1, 1), (0, 0, 93, 1), (0, 0, 0, 17), (0, 0, 0, 0)]:
        with pytest.raises(ValueError):
            build_params(*bad)


def test_parse_valid_payload():
    r = parse_response(payload())
    assert len(r.hours) == 24 and r.hours[3].ghi == 30.0 and r.hours[0].cloud == 50.0 and r.rejected_values == 0
    assert r.meta["elevation"] == 12.0 and r.hours == sorted(r.hours, key=lambda h: h.t)


def test_missing_optional_fields_become_none_not_errors():
    p = payload()
    del p["hourly"]["cloud_cover"]
    assert all(h.cloud is None and h.ghi is not None for h in parse_response(p).hours)


def test_bad_values_are_rejected_individually():
    p = payload(shortwave_radiation=[None, float("nan"), -5, 99999, "x", 100.0] + [0.0] * 18)
    r = parse_response(p)
    assert [h.ghi for h in r.hours[:6]] == [None, None, None, None, None, 100.0] and r.rejected_values == 4


@pytest.mark.parametrize("mutate,category", [
    (lambda p: p.pop("hourly"), "schema_changed"),
    (lambda p: p["hourly"].pop("time"), "schema_changed"),
    (lambda p: p["hourly"].pop("shortwave_radiation"), "schema_changed"),
    (lambda p: p["hourly_units"].update(shortwave_radiation="kWh/m2"), "schema_changed"),
    (lambda p: p["hourly"].update(temperature_2m=[1.0]), "invalid_response"),
    (lambda p: p["hourly"].update(time=["2026-01-01T00:00"] * 24), "invalid_response"),
])
def test_schema_problems_are_classified(mutate, category):
    p = payload()
    mutate(p)
    with pytest.raises(WeatherError) as e:
        parse_response(p)
    assert e.value.category == category


def test_api_error_object_and_non_object():
    with pytest.raises(WeatherError) as e:
        parse_response({"error": True, "reason": "Latitude must be in range"})
    assert e.value.category == "http_error" and "Latitude" in e.value.message
    with pytest.raises(WeatherError):
        parse_response([1, 2])


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_success_sends_expected_query():
    seen = {}
    def h(req):
        seen.update(dict(req.url.params))
        return httpx.Response(200, json=payload())
    r = fetch_open_meteo(9.97, 76.28, client=client_for(h))
    assert len(r.hours) == 24 and seen["timeformat"] == "unixtime" and seen["latitude"] == "9.97"


@pytest.mark.parametrize("handler,category", [
    (lambda req: (_ for _ in ()).throw(httpx.ConnectError("no route")), "offline"),
    (lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("slow")), "timeout"),
    (lambda req: httpx.Response(429, json={}), "rate_limited"),
    (lambda req: httpx.Response(500, json={"error": True, "reason": "boom"}), "http_error"),
    (lambda req: httpx.Response(200, content=b"<html>captive portal</html>"), "invalid_response"),
    (lambda req: httpx.Response(200, json={"hello": "world"}), "schema_changed"),
])
def test_fetch_failure_categories(handler, category):
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(9.97, 76.28, client=client_for(handler))
    assert e.value.category == category


def test_weather_expected_wh_math_and_coverage_rule():
    hours = [(T0 + 3600 * i, 500.0) for i in range(1, 25)]                       # 24 hourly means, (start, end]
    wh, n = weather_expected_wh(hours, 20.0, T0, T0 + 86400)
    assert n == 24 and wh == pytest.approx(24 * 20 * 0.5 * 0.9)
    assert weather_expected_wh(hours[:19], 20.0, T0, T0 + 86400) == (None, 19)    # too sparse: no estimate
    holes = [(t, None if i % 2 else g) for i, (t, g) in enumerate(hours)]
    assert weather_expected_wh(holes, 20.0, T0, T0 + 86400)[0] is None
    assert weather_expected_wh(hours, 20.0, T0 + 86400, T0 + 2 * 86400) == (None, 0)   # window without data


def ok_payload():
    return payload()


@pytest.mark.parametrize("handler,category", [
    (lambda req: httpx.Response(502, content=b"<html>bad gateway</html>"), "http_error"),       # status wins over body type
    (lambda req: httpx.Response(503, json={}), "http_error"),
    (lambda req: httpx.Response(302, headers={"location": "http://portal/login"}), "http_error"),
    (lambda req: httpx.Response(400, json={"error": True, "reason": "bad"}), "http_error"),
    (lambda req: httpx.Response(404, content=b"nope"), "invalid_response"),                      # 4xx non-JSON
    (lambda req: (_ for _ in ()).throw(httpx.TooManyRedirects("loop")), "invalid_response"),
    (lambda req: (_ for _ in ()).throw(httpx.DecodingError("gzip")), "invalid_response"),
    (lambda req: (_ for _ in ()).throw(httpx.ConnectTimeout("t")), "timeout"),                   # subclass ordering
    (lambda req: (_ for _ in ()).throw(httpx.RemoteProtocolError("p")), "offline"),
])
def test_more_failure_classifications(handler, category):
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(9.97, 76.28, client=client_for(handler))
    assert e.value.category == category


def test_rate_limit_carries_retry_after_seconds():
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(9.97, 76.28, client=client_for(lambda r: httpx.Response(429, headers={"retry-after": "120"}, json={})))
    assert e.value.category == "rate_limited" and e.value.retry_after_s == 120 and "120" in e.value.message


def test_invalid_config_is_classified_not_raised_raw():
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(95, 0, client=client_for(lambda r: httpx.Response(200, json=ok_payload())))
    assert e.value.category == "invalid_config"
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(9.97, 76.28, base_url="not a url", timeout_s=1)
    assert e.value.category in ("invalid_config", "offline")        # httpx reports unsupported protocol as a transport error


def test_degenerate_but_well_formed_payloads_are_not_accepted():
    with pytest.raises(WeatherError) as e:
        parse_response({"hourly": {"time": [], "shortwave_radiation": []}})
    assert e.value.category == "invalid_response"
    with pytest.raises(WeatherError) as e:
        parse_response({"hourly": {"time": [1, 2], "shortwave_radiation": [None, None]}})
    assert "no usable" in e.value.message
    with pytest.raises(WeatherError) as e:                              # 3 of 4 values implausible: scale/unit probably changed
        parse_response({"hourly": {"time": [1, 2, 3, 4], "shortwave_radiation": [1.0, 99999, 99999, 99999]}})
    assert e.value.category == "schema_changed"
    r = parse_response({"hourly": {"time": [1, 2, 3, 4, 5, 6, 7, 8], "shortwave_radiation": [1, 2, 3, 4, 5, 6, 7, 99999]}})
    assert r.rejected_values == 1                                       # a single bad value is dropped, not fatal


def test_integer_valued_float_timestamps_are_accepted():
    r = parse_response({"hourly": {"time": [1.0, 2.0], "shortwave_radiation": [1, 2]}})
    assert [h.t for h in r.hours] == [1, 2]
    with pytest.raises(WeatherError):
        parse_response({"hourly": {"time": [1.5, 2.5], "shortwave_radiation": [1, 2]}})


@pytest.mark.parametrize("value,now,expected", [
    ("120", None, 120), ("0", None, 0), (" 30 ", None, 30), ("99999", None, 3600),          # clamped to one hour
    ("Wed, 21 Oct 2026 07:28:00 GMT", 1792567680 - 90, 90),                                    # HTTP-date, 90 s ahead
    ("Wed, 21 Oct 2026 07:28:00 GMT", 1792567680 + 500, 0),                                    # date in the past
    ("-5", None, None), ("soon", None, None), ("", None, None), (None, None, None), ("٣", None, None),
    ("Wed, 21 Oct 2026 07:28:00", None, None),                                                 # no timezone: ambiguous, ignored
])
def test_parse_retry_after(value, now, expected):
    from app.services.weather import parse_retry_after
    assert parse_retry_after(value, now) == expected


def test_retry_after_on_503_is_kept_but_ignored_on_other_5xx():
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(9.97, 76.28, client=client_for(lambda r: httpx.Response(503, headers={"retry-after": "45"}, json={})))
    assert e.value.category == "http_error" and e.value.retry_after_s == 45
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(9.97, 76.28, client=client_for(lambda r: httpx.Response(500, headers={"retry-after": "45"}, json={})))
    assert e.value.retry_after_s is None
    with pytest.raises(WeatherError) as e:
        fetch_open_meteo(9.97, 76.28, client=client_for(lambda r: httpx.Response(429, json={})))
    assert e.value.retry_after_s is None
