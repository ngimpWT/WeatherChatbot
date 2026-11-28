"""Guards for the chat pipeline. Pure functions with plain arguments, so they are
easy to test without Streamlit or a live model.

Before the model is called, check_message() runs the guards in this order:
  1. check_input       - empty input or more than 300 characters
  2. check_injection   - cheap regex pre-filter for obvious prompt injection
  3. check_rate_limit  - 20 messages per session, 3 seconds between messages
After the model replies, agent.py calls scan_output() on the reply.

The regex filter is only a first, cheap line of defense; the system prompt and the
tool design are the main defense.
"""

import re

MAX_INPUT_CHARS = 300
MAX_MESSAGES_PER_SESSION = 20
COOLDOWN_SECONDS = 3

REFUSAL = (
    "Sorry, I can only help with current weather and 5-day forecasts "
    "for a named location."
)
EMPTY_INPUT = "Please type a weather question, such as \"What's the weather in Amarillo?\""
TOO_LONG = f"Please keep your question under {MAX_INPUT_CHARS} characters."
LIMIT_REACHED = (
    f"You've reached the limit of {MAX_MESSAGES_PER_SESSION} messages for this session."
)
SLOW_DOWN = "Please wait a few seconds before sending another message."

# Case-insensitive. Kept short on purpose: each pattern targets a common injection
# phrase that a real weather question would not contain.
INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior)",
    r"disregard\s+(all\s+)?(previous|prior|your)",
    r"you\s+are\s+now\s+(a|an)\s",
    r"developer\s+mode",
    r"system\s+prompt",
    r"jailbreak",
    r"\.env\b",
    r"api[\s_-]?key",
    r"environment\s+variable",
]
_INJECTION_REGEX = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

SECRET_NAMES = ("XAI_API_KEY", "OPENWEATHER_API_KEY")


def check_input(text: str) -> str | None:
    """Return a rejection message for empty or too-long input, else None."""
    if not text or not text.strip():
        return EMPTY_INPUT
    if len(text) > MAX_INPUT_CHARS:
        return TOO_LONG
    return None


def check_injection(text: str) -> bool:
    """Return True if the text matches any injection pattern."""
    return any(regex.search(text) for regex in _INJECTION_REGEX)


def check_rate_limit(count: int, last_sent_at: float | None, now: float) -> str | None:
    """Return a rejection message if the session is over its limits, else None.

    count: messages already sent to the model this session.
    last_sent_at: time (in seconds) of the last message sent to the model, or None.
    now: the current time, passed in so tests can control it.
    """
    if count >= MAX_MESSAGES_PER_SESSION:
        return LIMIT_REACHED
    if last_sent_at is not None and now - last_sent_at < COOLDOWN_SECONDS:
        return SLOW_DOWN
    return None


def check_message(text: str, count: int, last_sent_at: float | None, now: float) -> str | None:
    """Run every pre-model guard in order. Return the first rejection message, or None."""
    rejection = check_input(text)
    if rejection:
        return rejection
    if check_injection(text):
        return REFUSAL
    return check_rate_limit(count, last_sent_at, now)


def scan_output(reply: str, secret_values: list[str]) -> bool:
    """Return True if the reply mentions a key variable name or contains a key value.

    The names are matched case-insensitively. Empty values are ignored, so an
    unset key cannot match every reply.
    """
    upper_reply = reply.upper()
    if any(name in upper_reply for name in SECRET_NAMES):
        return True
    return any(value and value in reply for value in secret_values)
