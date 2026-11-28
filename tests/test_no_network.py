"""Proves the conftest.py network block works, so no other test can reach a live API.

These use real clients on purpose. If the block ever stops working, the request
would carry only the fake test keys from conftest.py, never a real one.
"""

import pytest
import requests
from langchain_xai import ChatXAI

from conftest import FAKE_XAI_KEY


def _blocked(exc: BaseException) -> bool:
    """True if our block's AssertionError is anywhere in the exception chain."""
    while exc is not None:
        if isinstance(exc, AssertionError) and "live network call" in str(exc):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def test_requests_cannot_reach_network():
    with pytest.raises(Exception) as info:
        requests.get("https://api.openweathermap.org/data/2.5/weather", timeout=5)
    assert _blocked(info.value)


def test_chatxai_cannot_reach_network():
    model = ChatXAI(model="grok-4.7", xai_api_key=FAKE_XAI_KEY, max_retries=0, timeout=5)
    with pytest.raises(Exception) as info:
        model.invoke("hi")
    assert _blocked(info.value)
