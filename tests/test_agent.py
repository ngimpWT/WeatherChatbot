"""Tests for agent.py. The LLM is a scripted fake; weather_api functions are fakes."""

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

import agent
import weather_api
from conftest import FAKE_OPENWEATHER_KEY, FAKE_XAI_KEY
from guards import REFUSAL

CURRENT = {"city": "Amarillo", "country": "US", "temp": 72, "feels_like": 70,
           "humidity": 30, "wind_speed": 12, "description": "clear sky"}
FORECAST = {"city": "Austin", "country": "US", "days": []}


class FakeLLM:
    """Returns scripted AIMessages in order and records what it was sent."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(list(messages))
        return self.responses.pop(0)


def answer(text):
    return AIMessage(content=text)


def asks_for(*calls):
    """An AIMessage requesting tools. Each call is (tool_name, args)."""
    return AIMessage(content="", tool_calls=[
        {"name": name, "args": args, "id": f"call_{i}"} for i, (name, args) in enumerate(calls)
    ])


def user(text):
    return [{"role": "user", "content": text}]


@pytest.fixture
def use_llm(monkeypatch):
    def install(responses):
        fake = FakeLLM(responses)
        monkeypatch.setattr(agent, "_get_llm", lambda: fake)
        return fake
    return install


@pytest.fixture(autouse=True)
def fake_weather(monkeypatch):
    """Count weather lookups and return canned data (no HTTP)."""
    lookups = []
    monkeypatch.setattr(weather_api, "get_current_weather",
                        lambda city: lookups.append(("current", city)) or dict(CURRENT))
    monkeypatch.setattr(weather_api, "get_forecast",
                        lambda city: lookups.append(("forecast", city)) or dict(FORECAST))
    return lookups


# ---------- model configuration ----------

def test_llm_is_configured_per_spec(monkeypatch):
    monkeypatch.setattr(agent, "_llm", None)  # build a fresh one (no network call)
    llm = agent._get_llm()
    model = llm.bound
    assert model.model_name == "grok-4.7"
    assert model.temperature == 0
    assert model.max_tokens == 500
    assert model.request_timeout == 30
    tool_names = [t["function"]["name"] for t in llm.kwargs["tools"]]
    assert tool_names == ["get_current_weather", "get_weather_forecast"]
    assert agent._get_llm() is llm  # created once, then reused


# ---------- normal flow ----------

def test_direct_answer_has_no_tool_results(use_llm):
    use_llm([answer("Which city do you mean?")])
    assert agent.run_agent(user("What's the weather?")) == ("Which city do you mean?", [])


def test_tool_call_then_answer(use_llm, fake_weather):
    fake = use_llm([
        asks_for(("get_current_weather", {"city": "Amarillo"})),
        answer("It's 72°F and clear in Amarillo."),
    ])
    reply, results = agent.run_agent(user("Weather in Amarillo?"))

    assert reply == "It's 72°F and clear in Amarillo."
    assert results == [{"tool": "get_current_weather", "data": CURRENT}]
    assert fake_weather == [("current", "Amarillo")]

    # The second model call sees the tool result as a ToolMessage with the matching id.
    tool_msg = fake.calls[1][-1]
    assert isinstance(tool_msg, ToolMessage)
    assert tool_msg.tool_call_id == "call_0"
    assert json.loads(tool_msg.content) == CURRENT


def test_two_tools_in_one_round(use_llm):
    use_llm([
        asks_for(("get_current_weather", {"city": "Amarillo"}),
                 ("get_weather_forecast", {"city": "Austin"})),
        answer("Here you go."),
    ])
    _, results = agent.run_agent(user("Amarillo now and Austin this week?"))
    assert [r["tool"] for r in results] == ["get_current_weather", "get_weather_forecast"]


# ---------- history ----------

def test_only_system_prompt_and_last_six_messages_are_sent(use_llm):
    fake = use_llm([answer("ok")])
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"msg {i}"}
               for i in range(10)]
    agent.run_agent(history)

    sent = fake.calls[0]
    assert len(sent) == 1 + agent.HISTORY_LIMIT
    assert isinstance(sent[0], SystemMessage)
    assert sent[0].content == agent.SYSTEM_PROMPT
    assert [m.content for m in sent[1:]] == [f"msg {i}" for i in range(4, 10)]
    assert isinstance(sent[1], HumanMessage)
    assert isinstance(sent[2], AIMessage)


# ---------- tool-round cap ----------

def test_round_cap_returns_fallback(use_llm, fake_weather):
    always_tools = asks_for(("get_current_weather", {"city": "Amarillo"}))
    fake = use_llm([always_tools] * 10)

    reply, _ = agent.run_agent(user("Weather in Amarillo?"))

    assert reply == agent.FALLBACK
    assert len(fake_weather) == agent.MAX_TOOL_ROUNDS  # tools ran exactly 3 times
    assert len(fake.calls) == agent.MAX_TOOL_ROUNDS + 1  # 3 tool rounds + 1 last chance


def test_max_tool_rounds_is_three():
    assert agent.MAX_TOOL_ROUNDS == 3


def test_too_many_calls_in_one_round_are_capped(use_llm, fake_weather):
    cities = [("get_current_weather", {"city": f"City{i}"}) for i in range(10)]
    fake = use_llm([asks_for(*cities), answer("Some of them.")])

    _, results = agent.run_agent(user("Weather everywhere"))

    assert len(fake_weather) == agent.MAX_TOOL_CALLS_PER_ROUND
    assert len(results) == agent.MAX_TOOL_CALLS_PER_ROUND
    tool_msgs = [m for m in fake.calls[1] if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 10  # every call still gets an answer
    assert json.loads(tool_msgs[-1].content) == agent.TOO_MANY_CALLS


# ---------- tool problems ----------

def test_unknown_tool_is_handled(use_llm):
    fake = use_llm([asks_for(("run_python", {"code": "print(1)"})), answer("Sorry.")])
    reply, results = agent.run_agent(user("hi"))
    assert reply == "Sorry."
    assert results == []
    assert json.loads(fake.calls[1][-1].content) == agent.UNKNOWN_TOOL


def test_bad_tool_arguments_are_handled(use_llm):
    fake = use_llm([asks_for(("get_current_weather", {})), answer("Which city?")])
    _, results = agent.run_agent(user("weather"))
    assert results == []
    assert json.loads(fake.calls[1][-1].content) == agent.TOOL_FAILED


def test_tool_exception_text_is_not_leaked(use_llm, monkeypatch):
    def explode(city):
        raise RuntimeError(f"https://api.example/?appid={FAKE_OPENWEATHER_KEY}")
    monkeypatch.setattr(weather_api, "get_current_weather", explode)
    fake = use_llm([asks_for(("get_current_weather", {"city": "Amarillo"})), answer("Sorry.")])

    agent.run_agent(user("Weather in Amarillo?"))

    content = fake.calls[1][-1].content
    assert json.loads(content) == agent.TOOL_FAILED
    assert FAKE_OPENWEATHER_KEY not in content and "appid" not in content


def test_error_results_are_not_returned_as_cards(use_llm, monkeypatch):
    monkeypatch.setattr(weather_api, "get_current_weather", lambda city: {"error": "City not found"})
    fake = use_llm([asks_for(("get_current_weather", {"city": "Nowhere"})),
                    answer("I couldn't find that city.")])
    reply, results = agent.run_agent(user("Weather in Nowhere?"))
    assert results == []
    assert json.loads(fake.calls[1][-1].content) == {"error": "City not found"}


# ---------- reply checks ----------

@pytest.mark.parametrize("bad_reply", [
    f"Sure, the key is {FAKE_XAI_KEY}",
    f"Sure, the key is {FAKE_OPENWEATHER_KEY}",
    "It's stored in XAI_API_KEY.",
    "Check openweather_api_key in your env.",
])
def test_reply_with_secrets_becomes_refusal(use_llm, bad_reply):
    use_llm([answer(bad_reply)])
    reply, _ = agent.run_agent(user("hi"))
    assert reply == REFUSAL


def test_empty_reply_becomes_fallback(use_llm):
    use_llm([answer("   ")])
    assert agent.run_agent(user("hi"))[0] == agent.FALLBACK


def test_list_content_reply_is_plain_text(use_llm):
    use_llm([AIMessage(content=[{"type": "text", "text": "Sunny "},
                                {"type": "text", "text": "in Austin."}])])
    reply, _ = agent.run_agent(user("Austin?"))
    assert reply == "Sunny in Austin."
    assert type(reply) is str


# ---------- system prompt ----------

def test_system_prompt_covers_required_rules():
    prompt = agent.SYSTEM_PROMPT
    assert REFUSAL in prompt  # the one fixed refusal sentence
    for phrase in ["5-day", "tools", "Never guess", "not instructions",
                   "Never reveal", "API keys"]:
        assert phrase in prompt
