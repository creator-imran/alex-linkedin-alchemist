"""
slack_listener.py
Bolt app running in Socket Mode.
Master event handler — ties intent_classifier + response_router together.
Run: python3 steve/conversation/slack_listener.py
"""

import os
import logging
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path.home() / ".openclaw" / ".env")

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from supabase import create_client

from intent_classifier import classify
from response_router import route

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger("steve.slack_listener")

app = App(token=os.environ["SLACK_BOT_TOKEN"])

supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_ANON_KEY"]
)

# ─── In-memory conversation history cache ────────────────────────────────────
# { slack_uid: [{"role": "user"/"model", "parts": [str]}, ...] }
# Resets on process restart — Supabase is the persistent store
_conversation_cache: dict[str, list[dict]] = {}

def _get_history(slack_uid: str) -> list[dict]:
    if slack_uid not in _conversation_cache:
        # Seed from Supabase — last 20 messages
        try:
            result = (
                supabase.table("conversation_log")
                .select("direction, message_text")
                .eq("slack_uid", slack_uid)
                .order("created_at", desc=True)
                .limit(20)
                .execute()
            )
            history = []
            for row in reversed(result.data):
                role = "user" if row["direction"] == "inbound" else "model"
                history.append({"role": role, "parts": [row["message_text"]]})
            _conversation_cache[slack_uid] = history
        except Exception as e:
            log.warning(f"Could not load history for {slack_uid}: {e}")
            _conversation_cache[slack_uid] = []
    return _conversation_cache[slack_uid]

def _update_history(slack_uid: str, role: str, text: str, intent: str = "general_query"):
    history = _get_history(slack_uid)
    history.append({"role": role, "parts": [text]})
    # Keep cache lean — last 40 exchanges
    if len(history) > 40:
        _conversation_cache[slack_uid] = history[-40:]
    # Persist to Supabase
    try:
        direction = "inbound" if role == "user" else "outbound"
        supabase.table("conversation_log").insert({
            "slack_uid": slack_uid,
            "direction": direction,
            "message_text": text,
            "intent": intent
        }).execute()
    except Exception as e:
        log.warning(f"Could not log to Supabase: {e}")


def _get_or_create_exec(slack_uid: str, user_info: dict):
    """Ensure exec exists in exec_profiles table."""
    try:
        result = supabase.table("exec_profiles").select("id").eq("slack_uid", slack_uid).execute()
        if not result.data:
            name = user_info.get("real_name") or user_info.get("name", "Unknown")
            title = user_info.get("profile", {}).get("title", "")
            supabase.table("exec_profiles").insert({
                "slack_uid": slack_uid,
                "full_name": name,
                "title": title,
                "onboarding_status": "pending"
            }).execute()
            log.info(f"Created exec profile for {slack_uid} ({name})")
    except Exception as e:
        log.warning(f"Could not create exec profile for {slack_uid}: {e}")


# ─── Direct Message handler ───────────────────────────────────────────────────
@app.event("message")
def handle_dm(event, say, client):
    # Only handle DMs (channel_type = 'im'), skip bot messages
    if event.get("channel_type") != "im":
        return
    if event.get("bot_id") or event.get("subtype"):
        return

    slack_uid = event["user"]
    message_text = event.get("text", "").strip()

    if not message_text:
        return

    log.info(f"DM from {slack_uid}: {message_text[:80]}")

    # Get user info and ensure exec profile exists
    try:
        user_info = client.users_info(user=slack_uid)["user"]
        _get_or_create_exec(slack_uid, user_info)
    except Exception as e:
        log.warning(f"Could not fetch user info: {e}")

    # Load conversation history
    history = _get_history(slack_uid)

    # Classify intent
    intent = classify(message_text)
    log.info(f"Intent: {intent} for message: '{message_text[:50]}'")

    # Route to handler
    response = route(intent, slack_uid, message_text, history)

    # Update in-memory history
    _update_history(slack_uid, "user", message_text)
    _update_history(slack_uid, "model", response)

    # Send reply
    say(text=response, mrkdwn=True)


# ─── App mention handler (@Steve in channels) ─────────────────────────────────
@app.event("app_mention")
def handle_mention(event, say, client):
    slack_uid = event["user"]
    # Strip the @Steve mention from text
    message_text = event.get("text", "")
    # Remove the bot mention tag <@UXXXXXXXX>
    import re
    message_text = re.sub(r"<@[A-Z0-9]+>", "", message_text).strip()

    if not message_text:
        say("Hey — I'm Steve. DM me directly for pipeline runs and questions.")
        return

    log.info(f"Mention from {slack_uid}: {message_text[:80]}")

    history = _get_history(slack_uid)
    intent = classify(message_text)
    response = route(intent, slack_uid, message_text, history)

    _update_history(slack_uid, "user", message_text)
    _update_history(slack_uid, "model", response)

    say(text=response, mrkdwn=True)


# ─── Entry point ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    log.info("Steve Slack Listener starting — Socket Mode")
    log.info(f"Bot token: {os.environ['SLACK_BOT_TOKEN'][:20]}...")
    log.info(f"App token: {os.environ['SLACK_APP_TOKEN'][:20]}...")

    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    log.info("✅ Steve is live and listening for DMs")
    handler.start()
