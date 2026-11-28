"""Shared test setup: obviously fake keys, and a hard block on all network access.

The xAI key is shared by the whole class, so no test may ever make a live call.
We block at the socket level (DNS lookups and connections), which stops every
HTTP library: requests for OpenWeather and the client used inside ChatXAI.
A test that forgets to mock something fails loudly instead of calling an API.
"""

import socket

import pytest

FAKE_OPENWEATHER_KEY = "fake-openweather-key-for-tests"
FAKE_XAI_KEY = "fake-xai-key-for-tests"


def _no_network(*args, **kwargs):
    raise AssertionError("A test tried to make a live network call")


@pytest.fixture(autouse=True)
def fake_keys_and_no_network(monkeypatch):
    monkeypatch.setenv("OPENWEATHER_API_KEY", FAKE_OPENWEATHER_KEY)
    monkeypatch.setenv("XAI_API_KEY", FAKE_XAI_KEY)
    monkeypatch.setattr(socket, "getaddrinfo", _no_network)
    monkeypatch.setattr(socket.socket, "connect", _no_network)
    monkeypatch.setattr(socket.socket, "connect_ex", _no_network)
