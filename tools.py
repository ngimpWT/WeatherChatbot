"""LangChain tool wrappers around weather_api.

The model reads each docstring to decide which tool to call, so the docstrings
say exactly when to use each one. The tools only pass the city through;
validation, HTTP, and error handling all live in weather_api.py.
"""

from langchain.tools import tool

import weather_api


@tool
def get_current_weather(city: str) -> dict:
    """Get the weather conditions RIGHT NOW for one named location.

    Use this for questions about the present moment, such as "What's the weather
    in Dallas?", "Is it cold in Denver right now?", or "How windy is it in Chicago?".
    Returns temperature (°F), feels-like (°F), humidity (%), wind speed (mph), and a
    short description.

    Do NOT use this for later today, tomorrow, upcoming days, highs/lows, or chance
    of rain; use get_weather_forecast for those.

    city: a city name, optionally followed by a state and country code, e.g.
    "Amarillo" or "Amarillo, TX, US". For US cities with a state, include ", US".
    """
    return weather_api.get_current_weather(city)


@tool
def get_weather_forecast(city: str) -> dict:
    """Get a daily forecast for the next 5 days (starting today) for one named location.

    Use this for questions about the future or about a whole day, such as "Will it
    rain tomorrow in Austin?", "What's the forecast for Seattle this week?", or
    "What's today's high in Phoenix?". Each day has a date (the city's local date),
    a low and high temperature (°F), the most common condition, and the highest
    chance of precipitation (0-100 %). The first day is today in the city's time zone.

    Only 5 days are available. Do NOT use this for conditions right now; use
    get_current_weather for that.

    city: a city name, optionally followed by a state and country code, e.g.
    "Amarillo" or "Amarillo, TX, US". For US cities with a state, include ", US".
    """
    return weather_api.get_forecast(city)


TOOLS = [get_current_weather, get_weather_forecast]
