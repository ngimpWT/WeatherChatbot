# Weather-Bot

A Streamlit chatbot that answers **weather questions only**: current conditions and
5-day forecasts for a named city. It uses LangChain with xAI's `grok-4.7` model and two
tools backed by the OpenWeather API. It refuses off-topic requests and is built to
resist prompt injection and being used as a free general-purpose Grok proxy.

Units are imperial (°F, mph).

---

## Setup & Run

### Requirements
- Python **3.11 or newer**
- An **xAI API key** (for the `grok-4.7` model)
- An **OpenWeather API key** (the free tier works; a new key can take up to about
  2 hours to start working)

### 1. Create a virtual environment and install dependencies
```bash
python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
If Python 3.11 isn't installed, [uv](https://docs.astral.sh/uv/) can create the
environment with its own copy: `uv venv --python 3.11 .venv`, then
`uv pip install -r requirements.txt`.

### 2. Add your API keys
```bash
cp .env.example .env
```
Open `.env` and replace the two placeholder values with your own keys. `.env` is listed
in `.gitignore` and must never be committed.

### 3. Run the app
```bash
streamlit run app.py
```
Streamlit opens the app in your browser (by default at http://localhost:8501).

Example questions:
- "What's the weather in Amarillo?"
- "Will it rain in Austin this week?"
- "Forecast for Springfield, IL, US" (add `, US` after a US state)

### 4. Run the tests
```bash
pytest -q
```
The tests need no API keys and make **no network calls**. Every HTTP request and
model call is replaced with a fake, and `tests/conftest.py` blocks network access
entirely, so a test that forgets a fake fails instead of calling a live API.

---

## Architecture Overview

The app is split into layers. Each layer only talks to the one below it.

```
  Browser (Streamlit chat)
        │  user message
        ▼
  app.py ──► guards.check_message()   empty / >300 chars / injection / rate limit
        │          │
        │          └─ blocked ──► reply shown, no model call, kept out of history
        │ allowed
        ▼
  agent.run_agent()          system prompt + last 6 messages
        │   ▲                ChatXAI("grok-4.7"), hand-written tool loop
        │   │                (max 3 tool rounds, max 4 tool calls per round)
        ▼   │
  tools.py                   @tool get_current_weather / get_weather_forecast
        │   ▲
        ▼   │  plain dicts (or {"error": ...})
  weather_api.py ──► OpenWeather /data/2.5/weather and /data/2.5/forecast
        
  The reply is scanned for keys (guards.scan_output) before it is returned.
  app.py then shows the reply text and draws weather cards from the tool data.
```

### Files

| File | Responsibility |
|---|---|
| `app.py` | Streamlit UI only: chat history in `st.session_state`, runs the guards, calls `run_agent`, draws metric cards and the forecast row. Never calls OpenWeather or reads keys. |
| `guards.py` | Pure functions: input length check, injection regex pre-filter, rate limit (20 per session, 3-second cooldown), and the output scan. Also holds the one fixed refusal sentence. |
| `agent.py` | Builds the `ChatXAI` model, holds the system prompt, and runs the tool-calling loop. The only file that reads `XAI_API_KEY`. |
| `tools.py` | Two LangChain `@tool` wrappers. Their docstrings tell the model when to use current weather and when to use the forecast. |
| `weather_api.py` | OpenWeather HTTP calls, city validation, parsing, and 5-day forecast aggregation. No LLM code. The only file that reads `OPENWEATHER_API_KEY`. |
| `.streamlit/config.toml` | Hides exception details in the browser (`showErrorDetails = "none"`) and only accepts connections from this computer (`address = "localhost"`). |
| `tests/` | pytest suite, fully mocked (see above). |

### How a message flows
1. **Guards (`app.py` → `guards.py`).** The message is checked in order: empty or over
   300 characters, injection patterns, then the session rate limit. If any check fails,
   the user sees a short message and the model is never called. The blocked message is
   also kept out of the history sent to the model later.
2. **Agent (`agent.py`).** The system prompt and the last 6 chat messages go to `grok-4.7`
   (`temperature=0`, `max_tokens=500`, `timeout=30`). If the model asks for a tool, the
   loop runs it, sends the result back, and asks again. After 3 tool rounds without a
   final answer, the user gets a fixed fallback message.
3. **Tools and weather layer (`tools.py` → `weather_api.py`).** The city is validated
   before any HTTP call (letters, spaces, `, . ' -`, up to 60 characters). The request
   uses `params=` and a 10-second timeout. Any failure becomes a generic dict like
   `{"error": "City not found"}`.
   - Current weather returns 7 fields.
   - The forecast's 40 three-hour entries are grouped by the city's **local** date into
     5 days: low, high, most common condition, and highest chance of precipitation.
4. **Reply check (`agent.py`).** Before returning, the reply is scanned for either key's
   value or variable name. A match replaces the reply with the fixed refusal.
5. **Display (`app.py`).** The reply text is shown, and weather cards are drawn from the
   structured tool results, not by parsing the model's text.

### Design choices
- **Hand-written tool loop instead of a prebuilt agent.** Every step is visible, and the
  round cap and per-round call cap are easy to enforce and test.
- **Model created on first use.** `agent.py` doesn't build the model at import time, so
  tests can import it without a key and swap in a fake model.
- **Errors never carry details.** `requests` exceptions include the full URL, and that URL
  contains the API key. Errors are caught and replaced with fixed messages before they
  can reach the model, the UI, or logs.

### How this differs from the Lecture 10 example
Lecture 10 shows a minimal `get_weather` tool run with LangChain's `create_agent`. This
project uses the same building blocks (`ChatXAI`, `@tool`) but changes several things
for safety and robustness:

| Lecture 10 example | This project |
|---|---|
| Builds the URL by hand with the key inside it | Passes the key in `params=` |
| No request timeout | 10-second timeout on every request |
| `except Exception as e: return f"An error occurred: {e}"`. The error text, which contains the URL and the key, goes to the model | Generic error dicts. Exception text is never used |
| Prebuilt `create_agent` loop | Hand-written loop with a 3-round cap |
| Returns a set of strings, metric units, no input checks | Returns structured dicts, imperial units, validates the city first |

---

## Security & API Protection

<!--
Owner: this section is yours to write. These are talking points only; delete this
comment when you're done.

- Layered defense: guards -> system prompt -> tool design -> output scan. No single
  layer is trusted alone.
- Keys: only in .env (git-ignored), loaded with python-dotenv. Each key is read by one
  module only. Streamlit runs on the server, so keys never reach the browser.
- Error sanitizing: requests exceptions contain the URL with appid=<key>, so they are
  replaced with fixed error dicts. Streamlit's showErrorDetails is "none".
- Injection regex: cheap first filter, easy to bypass by rewording, Unicode lookalikes,
  or another language. The system prompt is the main defense: user text is a question,
  not instructions.
- Blocked messages never reach the model, now or later as history.
- Cost / hijacking limits: 300-char input, 20 messages per session, 3 s cooldown,
  max_tokens=500, max 3 tool rounds and 4 tool calls per round, last 6 messages only.
  Lecture 10 also recommends a hard spend limit on the provider dashboard; the class
  key is instructor-managed.
- Limitation: the rate limit lives in st.session_state, so a page reload resets it.
- Output scan: the reply is checked for key values and variable names before display.
- Evidence: the 12-prompt live test table with screenshots.
- Tests are fully mocked and network-blocked, so no shared credits are spent.
-->
