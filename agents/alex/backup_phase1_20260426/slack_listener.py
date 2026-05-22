"""
Alex — Slack Listener (Build Phase 1)
=====================================
Independent Slack Bolt listener for Alex. Does NOT share any code or env vars
with Steve. Uses ALEX_SLACK_BOT_TOKEN and ALEX_SLACK_APP_TOKEN.

In Build Phase 1, this listener:
  - Receives DMs from authorized executives (and Imran for testing)
  - Classifies intent (stub for Phase 1)
  - Routes to a stub responder that introduces Alex
  - Logs every exchange to alex_conversation_log

Phase 2 will add: welcome sequence, Alchemist phase routing, file upload handling.
"""

import os
from typing import List, Dict

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from intent_classifier import classify
from response_router import route, ensure_exec_profile, get_history

app = App(token=os.environ["ALEX_SLACK_BOT_TOKEN"])


# ─── Authorization gate ──────────────────────────────────────────────────────
# Alex only talks to the 5 named executives + Imran (for testing).
# Other Slack users get a polite redirect.
#
# Slack UIDs are populated as we onboard. Imran's UID is the only one we know
# at Phase 1. Add the executives' UIDs to AUTHORIZED_SLACK_UIDS in .env as
# they get onboarded.
#
# Format: ALEX_AUTHORIZED_UIDS="U09JEG7H98F,U01ABCDEFGH,U02ABCDEFGH"
def _authorized_uids() -> set:
    raw = os.environ.get("ALEX_AUTHORIZED_UIDS", "")
    return {uid.strip() for uid in raw.split(",") if uid.strip()}


def _is_authorized(slack_uid: str) -> bool:
    authorized = _authorized_uids()
    if not authorized:
        # If no allowlist is set, accept all (Phase 1 testing convenience).
        # In production, the allowlist must be populated.
        return True
    return slack_uid in authorized


# ─── Slack event handler ─────────────────────────────────────────────────────
@app.event("message")
def handle_message_events(body, say, logger):
    event = body.get("event", {})

    # Skip bot messages and message edits
    if event.get("subtype") == "bot_message":
        return
    if event.get("subtype") == "message_changed":
        return

    # DMs only
    if event.get("channel_type") != "im":
        return

    user_id = event.get("user")
    text = (event.get("text") or "").strip()
    files = event.get("files") or []

    if not user_id:
        return
    if not text and not files:
        return

    # Authorization check
    if not _is_authorized(user_id):
        say(
            "Hi — I'm Alex, the executive coaching agent for Inspirit Vision. "
            "I work with a specific group of executives on a structured project. "
            "If you'd like to be onboarded, please reach out to Imran directly."
        )
        return

    # Ensure exec_profiles row exists for this user
    ensure_exec_profile(user_id)

    print(f"[alex] DM from {user_id}: {text[:80]}{'...' if len(text) > 80 else ''}")
    if files:
        print(f"[alex]   ({len(files)} file(s) attached)")

    # Classify intent
    intent = classify(text, has_files=bool(files))
    print(f"[alex] Intent: {intent}")

    # Pull recent history
    history = get_history(user_id)

    # Route to handler
    response = route(intent, user_id, text, history, files=files)

    # Send response (in Phase 1 this is a single message; Phase 2 will introduce chunking)
    if isinstance(response, list):
        for chunk in response:
            say(chunk)
    else:
        say(response)


# ─── App-mention handler (in case Imran @-mentions Alex in a channel) ────────
@app.event("app_mention")
def handle_app_mention(body, say, logger):
    say(
        "Hi — I'm Alex. I work with executives via direct messages, not in channels. "
        "DM me directly to start a session."
    )


# ─── Entrypoint ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Alex is live and listening for DMs.")
    handler = SocketModeHandler(app, os.environ["ALEX_SLACK_APP_TOKEN"])
    handler.start()
