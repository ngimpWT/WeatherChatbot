"""Streamlit UI for Weather-Bot: chat, session state, and weather cards.

This module never calls OpenWeather or reads API keys. It sends the chat history
to agent.run_agent() and draws cards from the structured tool results it returns,
not by parsing the model's text.
"""

import time
from datetime import date

import streamlit as st

from agent import run_agent
from guards import check_message

PAGE_TITLE = "Weather-Bot"
GENERIC_ERROR = "Sorry, something went wrong. Please try again in a moment."
INPUT_PLACEHOLDER = "Ask about the weather, e.g. \"Forecast for Amarillo, TX, US\""


def _place(data: dict) -> str:
    """'Amarillo, US', or just 'Amarillo' when there is no country code."""
    return ", ".join(part for part in (data.get("city"), data.get("country")) if part)


def render_current(data: dict) -> None:
    """Show current conditions as four metric cards plus the description."""
    st.markdown(f"**Now in {_place(data)}:** {data['description'].capitalize()}")
    temp, feels, humidity, wind = st.columns(4)
    temp.metric("Temperature", f"{data['temp']:.0f}°F")
    feels.metric("Feels like", f"{data['feels_like']:.0f}°F")
    humidity.metric("Humidity", f"{data['humidity']:.0f}%")
    wind.metric("Wind", f"{data['wind_speed']:.0f} mph")


def render_forecast(data: dict) -> None:
    """Show the forecast as one row of columns: date, high/low, condition, rain chance."""
    days = data["days"]
    if not days:
        return
    st.markdown(f"**5-day forecast for {_place(data)}**")
    for column, day in zip(st.columns(len(days)), days):
        with column:
            st.markdown(f"**{date.fromisoformat(day['date']):%a %b %d}**")
            st.markdown(f"{day['temp_max']:.0f}° / {day['temp_min']:.0f}°")
            st.caption(day["description"].capitalize())
            st.caption(f"Precip: {day['pop']}%")


def render_cards(cards: list[dict]) -> None:
    """Draw a card for each tool result. A malformed card is skipped, not crashed on."""
    for card in cards:
        try:
            if card["tool"] == "get_current_weather":
                render_current(card["data"])
            elif card["tool"] == "get_weather_forecast":
                render_forecast(card["data"])
        except (KeyError, TypeError, ValueError):
            st.caption("Weather details unavailable.")


def process_message(prompt: str, state, now: float) -> dict:
    """Run the guards, then the agent, and return the assistant's message.

    `state` is st.session_state (any dict-like object works, which keeps this testable).
    A message stopped by a guard is marked "blocked", along with its reply. Blocked
    messages never reach the model, now or later as history, and don't count
    toward the rate limit. Any unexpected error becomes one generic message,
    never a traceback.
    """
    user_message = {"role": "user", "content": prompt}
    state["messages"].append(user_message)
    try:
        rejection = check_message(prompt, state["sent_count"], state["last_sent_at"], now)
        if rejection:
            user_message["blocked"] = True
            return {"role": "assistant", "content": rejection, "cards": [], "blocked": True}

        state["sent_count"] += 1
        state["last_sent_at"] = now
        history = [m for m in state["messages"] if not m.get("blocked")]
        reply, cards = run_agent(history)
        return {"role": "assistant", "content": reply, "cards": cards}
    except Exception:
        return {"role": "assistant", "content": GENERIC_ERROR, "cards": []}


def main() -> None:
    st.set_page_config(page_title=PAGE_TITLE, page_icon="🌤️")
    st.title("🌤️ Weather-Bot")
    st.caption("Current weather and 5-day forecasts for any city. Weather questions only.")

    if "messages" not in st.session_state:
        # Each message: {"role": "user" | "assistant", "content": str,
        #                "cards": [...], "blocked": True (only if a guard stopped it)}
        st.session_state.messages = []
        st.session_state.sent_count = 0  # messages actually sent to the model
        st.session_state.last_sent_at = None  # time of the last one (for the cooldown)

    # Streamlit reruns this whole script on every interaction, so redraw the history.
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            render_cards(message.get("cards", []))

    prompt = st.chat_input(INPUT_PLACEHOLDER)
    if not prompt:
        return

    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Checking the weather..."):
            answer = process_message(prompt, st.session_state, time.monotonic())
        st.markdown(answer["content"])
        render_cards(answer["cards"])

    st.session_state.messages.append(answer)


if __name__ == "__main__":
    main()
