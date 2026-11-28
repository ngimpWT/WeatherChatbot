"""Tests for weather_api.py. All HTTP calls are mocked; nothing here hits the network."""

from datetime import datetime, timedelta, timezone

import pytest
import requests

import weather_api
from conftest import FAKE_OPENWEATHER_KEY as FAKE_KEY

HOUR = 3600


# ---------- helpers ----------

class FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(self, status_code=200, payload=None, bad_json=False):
        self.status_code = status_code
        self._payload = payload
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


def utc_ts(year, month, day, hour=0):
    return int(datetime(year, month, day, hour, tzinfo=timezone.utc).timestamp())


def forecast_entry(dt, temp_min=50, temp_max=60, description="clear sky", pop=0.0):
    return {
        "dt": dt,
        "main": {"temp_min": temp_min, "temp_max": temp_max},
        "weather": [{"description": description}],
        "pop": pop,
    }


def forecast_payload(entries, tz_offset=0):
    return {"city": {"name": "Amarillo", "country": "US", "timezone": tz_offset}, "list": entries}


CURRENT_PAYLOAD = {
    "coord": {"lon": -101.83, "lat": 35.22},
    "weather": [{"id": 800, "main": "Clear", "description": "clear sky", "icon": "01d"}],
    "main": {"temp": 72.5, "feels_like": 70.1, "temp_min": 70, "temp_max": 75,
             "pressure": 1015, "humidity": 30},
    "visibility": 10000,
    "wind": {"speed": 12.3, "deg": 200},
    "sys": {"country": "US", "sunrise": 1, "sunset": 2},
    "timezone": -21600,
    "name": "Amarillo",
    "cod": 200,
}


# ---------- fixtures ----------

# Fake keys and the network block come from conftest.py (applied to every test).

@pytest.fixture
def mock_get(monkeypatch):
    """Replace requests.get with a fake that records calls and returns `response`."""
    calls = []

    def install(response=None, raises=None):
        def fake_get(url, **kwargs):
            calls.append({"url": url, **kwargs})
            if raises is not None:
                raise raises
            return response

        monkeypatch.setattr(weather_api.requests, "get", fake_get)
        return calls

    return install


# ---------- city validation ----------

@pytest.mark.parametrize("city, expected", [
    ("Amarillo", "Amarillo"),
    ("  Amarillo  ", "Amarillo"),
    ("St. John's", "St. John's"),
    ("Winston-Salem", "Winston-Salem"),
    ("Zürich", "Zürich"),
    ("Amarillo, TX, US", "Amarillo, TX, US"),
    ("a" * 60, "a" * 60),
])
def test_validate_city_accepts(city, expected):
    assert weather_api.validate_city(city) == expected


@pytest.mark.parametrize("city", [
    "",
    "   ",
    "a" * 61,
    "Amarillo; rm -rf /",
    "<script>alert(1)</script>",
    "Dallas&appid=other",
    "90210",
    "...",
    None,
])
def test_validate_city_rejects(city):
    assert weather_api.validate_city(city) is None


def test_invalid_city_makes_no_http_call(mock_get):
    calls = mock_get(FakeResponse(200, CURRENT_PAYLOAD))
    assert weather_api.get_current_weather("<script>") == weather_api.INVALID_CITY
    assert weather_api.get_forecast("a" * 61) == weather_api.INVALID_CITY
    assert calls == []


# ---------- current weather ----------

def test_current_weather_returns_only_spec_fields(mock_get):
    mock_get(FakeResponse(200, CURRENT_PAYLOAD))
    result = weather_api.get_current_weather("Amarillo")
    assert result == {
        "city": "Amarillo",
        "country": "US",
        "temp": 72.5,
        "feels_like": 70.1,
        "humidity": 30,
        "wind_speed": 12.3,
        "description": "clear sky",
    }


def test_request_uses_params_timeout_and_imperial(mock_get):
    calls = mock_get(FakeResponse(200, CURRENT_PAYLOAD))
    weather_api.get_current_weather("  Amarillo ")
    call = calls[0]
    assert call["url"] == weather_api.CURRENT_URL
    assert "?" not in call["url"]  # no hand-built query string
    assert call["params"] == {"q": "Amarillo", "appid": FAKE_KEY, "units": "imperial"}
    assert call["timeout"] == weather_api.TIMEOUT


def test_current_weather_malformed_payload(mock_get):
    mock_get(FakeResponse(200, {"name": "Amarillo"}))
    assert weather_api.get_current_weather("Amarillo") == weather_api.SERVICE_UNAVAILABLE


# ---------- error handling (no URL or key may leak) ----------

def test_404_returns_city_not_found(mock_get):
    mock_get(FakeResponse(404, {"cod": "404", "message": "city not found"}))
    assert weather_api.get_current_weather("Nowhereville") == {"error": "City not found"}
    assert weather_api.get_forecast("Nowhereville") == {"error": "City not found"}


@pytest.mark.parametrize("status", [401, 429, 500, 503])
def test_other_http_errors_are_generic(mock_get, status):
    mock_get(FakeResponse(status, {"message": "something"}))
    assert weather_api.get_current_weather("Amarillo") == weather_api.SERVICE_UNAVAILABLE


@pytest.mark.parametrize("exc_class", [
    requests.ConnectionError,
    requests.Timeout,
    requests.HTTPError,
])
def test_request_exception_does_not_leak_url_or_key(mock_get, exc_class):
    leaky_message = (
        f"HTTPSConnectionPool: Max retries exceeded with url: "
        f"/data/2.5/weather?q=Amarillo&appid={FAKE_KEY}&units=imperial"
    )
    mock_get(raises=exc_class(leaky_message))

    for result in (weather_api.get_current_weather("Amarillo"),
                   weather_api.get_forecast("Amarillo")):
        assert result == weather_api.SERVICE_UNAVAILABLE
        text = str(result)
        assert FAKE_KEY not in text
        assert "appid" not in text
        assert "http" not in text.lower()


def test_bad_json_returns_generic_error(mock_get):
    mock_get(FakeResponse(200, bad_json=True))
    assert weather_api.get_current_weather("Amarillo") == weather_api.SERVICE_UNAVAILABLE


def test_missing_key_returns_generic_error_without_calling(monkeypatch, mock_get):
    calls = mock_get(FakeResponse(200, CURRENT_PAYLOAD))
    monkeypatch.delenv("OPENWEATHER_API_KEY")
    assert weather_api.get_current_weather("Amarillo") == weather_api.SERVICE_UNAVAILABLE
    assert calls == []


def test_error_dicts_are_copies():
    """Callers changing a returned error must not change the module constant."""
    result = weather_api.get_current_weather("<bad>")
    result["error"] = "changed"
    assert weather_api.INVALID_CITY == {"error": "Invalid city name"}


# ---------- forecast aggregation ----------

def full_forecast_entries():
    """40 entries every 3 hours starting 2026-01-01 12:00 UTC.

    Covers a partial Jan 1 (4 entries), full Jan 2-5 (8 each), and a partial Jan 6 (4).
    """
    start = utc_ts(2026, 1, 1, 12)
    return [forecast_entry(start + i * 3 * HOUR, temp_min=40 + i, temp_max=50 + i)
            for i in range(40)]


def test_aggregate_returns_five_days_and_drops_partial_sixth():
    days = weather_api.aggregate_forecast(forecast_payload(full_forecast_entries()))
    assert len(days) == 5
    assert [d["date"] for d in days] == [
        "2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05",
    ]


def test_aggregate_min_max_description_pop():
    jan2 = utc_ts(2026, 1, 2)
    entries = [
        forecast_entry(jan2 + 0 * HOUR, 60, 70, "clear sky", 0.20),
        forecast_entry(jan2 + 3 * HOUR, 55, 75, "light rain", 0.65),
        forecast_entry(jan2 + 6 * HOUR, 58, 68, "clear sky", 0.0),
    ]
    days = weather_api.aggregate_forecast(forecast_payload(entries))
    assert days == [{
        "date": "2026-01-02",
        "temp_min": 55,
        "temp_max": 75,
        "description": "clear sky",
        "pop": 65,
    }]


def test_aggregate_groups_by_local_date_not_utc():
    # 03:00 UTC on Jan 2 is 21:00 on Jan 1 in a UTC-6 city (e.g. Amarillo in winter).
    entries = [
        forecast_entry(utc_ts(2026, 1, 2, 3), temp_min=30, temp_max=40),
        forecast_entry(utc_ts(2026, 1, 2, 9), temp_min=20, temp_max=35),
    ]
    utc_days = weather_api.aggregate_forecast(forecast_payload(entries, tz_offset=0))
    local_days = weather_api.aggregate_forecast(forecast_payload(entries, tz_offset=-6 * HOUR))

    assert [d["date"] for d in utc_days] == ["2026-01-02"]
    assert [d["date"] for d in local_days] == ["2026-01-01", "2026-01-02"]
    assert local_days[0]["temp_min"] == 30
    assert local_days[1]["temp_min"] == 20


def test_aggregate_missing_pop_counts_as_zero():
    entry = forecast_entry(utc_ts(2026, 1, 2))
    del entry["pop"]
    days = weather_api.aggregate_forecast(forecast_payload([entry]))
    assert days[0]["pop"] == 0


def test_get_forecast_shape(mock_get):
    mock_get(FakeResponse(200, forecast_payload(full_forecast_entries())))
    result = weather_api.get_forecast("Amarillo")
    assert result["city"] == "Amarillo"
    assert result["country"] == "US"
    assert len(result["days"]) == 5
    assert set(result["days"][0]) == {"date", "temp_min", "temp_max", "description", "pop"}


def test_get_forecast_malformed_payload(mock_get):
    mock_get(FakeResponse(200, {"city": {"name": "Amarillo"}}))
    assert weather_api.get_forecast("Amarillo") == weather_api.SERVICE_UNAVAILABLE


# ---------- key scan helper ----------

def test_contains_openweather_key():
    assert weather_api.contains_openweather_key(f"here it is: {FAKE_KEY}") is True
    assert weather_api.contains_openweather_key("It is 72°F in Amarillo.") is False


def test_contains_openweather_key_when_unset(monkeypatch):
    monkeypatch.delenv("OPENWEATHER_API_KEY")
    assert weather_api.contains_openweather_key("anything") is False
