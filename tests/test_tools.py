"""Tests for tools.py. weather_api functions are replaced with fakes."""

import tools
import weather_api


def test_current_tool_calls_current_weather(monkeypatch):
    seen = []
    monkeypatch.setattr(weather_api, "get_current_weather",
                        lambda city: seen.append(city) or {"city": city, "temp": 70})
    assert tools.get_current_weather.invoke({"city": "Amarillo"}) == {"city": "Amarillo", "temp": 70}
    assert seen == ["Amarillo"]


def test_forecast_tool_calls_get_forecast(monkeypatch):
    seen = []
    monkeypatch.setattr(weather_api, "get_forecast",
                        lambda city: seen.append(city) or {"city": city, "days": []})
    assert tools.get_weather_forecast.invoke({"city": "Austin"}) == {"city": "Austin", "days": []}
    assert seen == ["Austin"]


def test_tools_pass_error_dicts_through(monkeypatch):
    monkeypatch.setattr(weather_api, "get_current_weather", lambda city: {"error": "City not found"})
    assert tools.get_current_weather.invoke({"city": "Nowhere"}) == {"error": "City not found"}


def test_tool_names_and_arguments():
    assert [t.name for t in tools.TOOLS] == ["get_current_weather", "get_weather_forecast"]
    for t in tools.TOOLS:
        assert list(t.args) == ["city"]


def test_docstrings_say_when_to_use_each_tool():
    current = tools.get_current_weather.description
    forecast = tools.get_weather_forecast.description
    assert "RIGHT NOW" in current
    assert "get_weather_forecast" in current  # points the model to the other tool
    assert "5 days" in forecast
    assert "get_current_weather" in forecast
