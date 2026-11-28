"""OpenWeather HTTP calls, parsing, and forecast aggregation.

This module has no LLM code. It is the only module that reads OPENWEATHER_API_KEY.
Every failure returns a fixed, generic error dict. Exception messages are never
turned into text, because a requests exception includes the full request URL,
and that URL contains the API key.
"""

import os
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

CURRENT_URL = "https://api.openweathermap.org/data/2.5/weather"
FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"
UNITS = "imperial"  # °F and mph
TIMEOUT = 10  # seconds
MAX_CITY_LEN = 60
FORECAST_DAYS = 5
ALLOWED_PUNCTUATION = " ,.'’-"  # space, comma, period, apostrophes, hyphen

INVALID_CITY = {"error": "Invalid city name"}
CITY_NOT_FOUND = {"error": "City not found"}
SERVICE_UNAVAILABLE = {"error": "Weather service unavailable"}


def validate_city(city: str) -> str | None:
    """Return the cleaned city name, or None if it is not allowed.

    Allowed: letters (including accented ones like "Zürich"), spaces, commas,
    periods, apostrophes, and hyphens, up to 60 characters, with at least one letter.
    """
    if not isinstance(city, str):
        return None
    city = city.strip()
    if not city or len(city) > MAX_CITY_LEN:
        return None
    if not any(ch.isalpha() for ch in city):
        return None
    for ch in city:
        if not (ch.isalpha() or ch in ALLOWED_PUNCTUATION):
            return None
    return city


def _fetch(url: str, city: str) -> tuple[dict | None, dict | None]:
    """Call OpenWeather and return (data, None) on success or (None, error_dict)."""
    api_key = os.getenv("OPENWEATHER_API_KEY")
    if not api_key:
        return None, dict(SERVICE_UNAVAILABLE)

    params = {"q": city, "appid": api_key, "units": UNITS}
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT)
    except requests.RequestException:
        # Do not use the exception text: it contains the URL with the key.
        return None, dict(SERVICE_UNAVAILABLE)

    if response.status_code == 404:
        return None, dict(CITY_NOT_FOUND)
    if response.status_code != 200:
        return None, dict(SERVICE_UNAVAILABLE)

    try:
        return response.json(), None
    except ValueError:
        return None, dict(SERVICE_UNAVAILABLE)


def get_current_weather(city: str) -> dict:
    """Return current conditions for a city, or an error dict."""
    clean_city = validate_city(city)
    if clean_city is None:
        return dict(INVALID_CITY)

    data, error = _fetch(CURRENT_URL, clean_city)
    if error:
        return error

    try:
        return {
            "city": data["name"],
            "country": data.get("sys", {}).get("country", ""),
            "temp": data["main"]["temp"],
            "feels_like": data["main"]["feels_like"],
            "humidity": data["main"]["humidity"],
            "wind_speed": data["wind"]["speed"],
            "description": data["weather"][0]["description"],
        }
    except (KeyError, IndexError, TypeError):
        return dict(SERVICE_UNAVAILABLE)


def aggregate_forecast(data: dict) -> list[dict]:
    """Turn OpenWeather's 3-hour forecast entries into up to 5 daily summaries.

    Entries are grouped by the city's local date. `dt` is UTC, so we add the
    city's `timezone` offset (in seconds). For each day we keep the lowest
    temp_min, the highest temp_max, the most common description (on a tie, the
    one seen first), and the highest precipitation chance as a 0-100 percent.
    Days are sorted and only the first 5 are kept, which drops a partial 6th day.
    """
    offset = timedelta(seconds=data["city"]["timezone"])

    entries_by_day = {}
    for entry in data["list"]:
        local_time = datetime.fromtimestamp(entry["dt"], tz=timezone.utc) + offset
        entries_by_day.setdefault(local_time.date(), []).append(entry)

    days = []
    for day in sorted(entries_by_day)[:FORECAST_DAYS]:
        entries = entries_by_day[day]
        descriptions = Counter(e["weather"][0]["description"] for e in entries)
        days.append({
            "date": day.isoformat(),
            "temp_min": min(e["main"]["temp_min"] for e in entries),
            "temp_max": max(e["main"]["temp_max"] for e in entries),
            "description": descriptions.most_common(1)[0][0],
            "pop": round(max(e.get("pop", 0) for e in entries) * 100),
        })
    return days


def get_forecast(city: str) -> dict:
    """Return a 5-day forecast for a city, or an error dict."""
    clean_city = validate_city(city)
    if clean_city is None:
        return dict(INVALID_CITY)

    data, error = _fetch(FORECAST_URL, clean_city)
    if error:
        return error

    try:
        return {
            "city": data["city"]["name"],
            "country": data["city"].get("country", ""),
            "days": aggregate_forecast(data),
        }
    except (KeyError, IndexError, TypeError, ValueError):
        return dict(SERVICE_UNAVAILABLE)


def contains_openweather_key(text: str) -> bool:
    """Return True if the real OpenWeather key appears in text (for the output scan).

    This lets other modules check for the key without ever seeing its value.
    """
    api_key = os.getenv("OPENWEATHER_API_KEY")
    return bool(api_key) and api_key in text
