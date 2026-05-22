"""
Alex — Response Router (Build Phase 1)
=======================================
Phase 1 responder. Introduces Alex, logs every exchange, and prepares the
Supabase infrastructure for Phase 2's Alchemist routing.

In Phase 1, intents are handled with stub responses. The architecture and
all helper functions (history loading, exec_profile creation, logging,
state management) are real and reusable in Phase 2.
"""

import os
from datetime import datetime, timezone
from typing import Dict, List, Optional

from openai import OpenAI
from supabase import create_client
from markdown_to_mrkdwn import SlackMarkdownConverter

# ─── Model + clients ─────────────────────────────────────────────────────────
MODEL = "anthropic/claude-sonnet-4.6"

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
)

supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_ANON_KEY"],
)

_converter = SlackMarkdownConverter()


# ─── Helpers ─────────────────────────────────────────────────────────────────
def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_slack_mrkdwn(text: str) -> str:
    """Convert standard Markdown (model output) to Slack mrkdwn before posting."""
    try:
        return _converter.convert(text)
    except Exception as e:
        print(f"[alex.response_router] mrkdwn convert error: {e}")
        return text


def _get_state(slack_uid: str) -> Optional[Dict]:
    """Fetch the alchemist_state row for this user, or None if it doesn't exist."""
    try:
        res = (
            supabase.table("alchemist_state")
            .select("*")
            .eq("slack_uid", slack_uid)
            .execute()
        )
        if res.data:
            return res.data[0]
        return None
    except Exception as e:
        print(f"[alex.response_router] _get_state error: {e}")
        return None


def _ensure_state(slack_uid: str) -> Dict:
    """Ensure an alchemist_state row exists for this user. Create with defaults if not."""
    state = _get_state(slack_uid)
    if state:
        return state
    try:
        new_state = {
            "slack_uid": slack_uid,
            "current_phase": "welcome",
            "current_step": None,
            "current_substep": None,
            "response_count_in_phase": 0,
            "welcome_sent": False,
        }
        supabase.table("alchemist_state").insert(new_state).execute()
        print(f"[alex.response_router] Created alchemist_state for {slack_uid}")
        return new_state
    except Exception as e:
        print(f"[alex.response_router] _ensure_state error: {e}")
        return {
            "slack_uid": slack_uid,
            "current_phase": "welcome",
            "welcome_sent": False,
        }


def ensure_exec_profile(slack_uid: str) -> None:
    """
    Ensure an exec_profiles row exists for this user.
    Phase 1 creates a placeholder; richer profile data comes via the Alchemist.
    """
    try:
        existing = (
            supabase.table("exec_profiles")
            .select("slack_uid")
            .eq("slack_uid", slack_uid)
            .execute()
        )
        if existing.data:
            return
        supabase.table("exec_profiles").insert(
            {
                "slack_uid": slack_uid,
                "alchemist_status": "not_started",
            }
        ).execute()
        print(f"[alex.response_router] Created exec_profiles for {slack_uid}")
    except Exception as e:
        # If exec_profiles has columns we're not aware of, the insert might fail.
        # We log and continue — alchemist_state is what Phase 1 plumbing actually needs.
        print(f"[alex.response_router] ensure_exec_profile note: {e}")


def _log(
    slack_uid: str,
    direction: str,
    message: str,
    intent: str,
    phase: Optional[str] = None,
    step: Optional[str] = None,
) -> None:
    """Log a turn to alex_conversation_log."""
    try:
        supabase.table("alex_conversation_log").insert(
            {
                "slack_uid": slack_uid,
                "direction": direction,
                "message": message,
                "intent": intent,
                "phase_at_time": phase,
                "step_at_time": step,
                "created_at": _utc_now(),
            }
        ).execute()
    except Exception as e:
        print(f"[alex.response_router] log error: {e}")


def get_history(slack_uid: str, limit: int = 20) -> List[Dict]:
    """Fetch the last `limit` exchanges for context. Used by Phase 2+ handlers."""
    try:
        res = (
            supabase.table("alex_conversation_log")
            .select("direction, message, created_at, phase_at_time")
            .eq("slack_uid", slack_uid)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return list(reversed(res.data or []))
    except Exception as e:
        print(f"[alex.response_router] get_history error: {e}")
        return []


# ─── Phase 1 stub handlers ───────────────────────────────────────────────────
# These return placeholder responses that introduce Alex and validate the
# infrastructure is wired correctly. Phase 2 will replace these with real
# Alchemist phase handlers.

PHASE_1_INTRO = (
    "Hi, I'm Alex.\n\n"
    "I'm a coaching agent built for Inspirit Vision's executive team. My job is "
    "to walk you through a structured process called The LinkedIn Alchemist — a "
    "5-phase system that rebuilds your LinkedIn profile around how the new 360Brew "
    "algorithm actually works.\n\n"
    "I'm not fully online yet. The infrastructure is in place, but the Alchemist "
    "itself is being built this week. When the system is ready, I'll send a proper "
    "welcome sequence and we'll begin.\n\n"
    "If you're seeing this message, it means the connection between you and me is "
    "working, which is exactly what I needed to confirm right now."
)

PHASE_1_OFF_TOPIC = (
    "That's outside what I'm built for. I focus on your LinkedIn profile and "
    "your voice, not on IAM technical questions or company intelligence. Imran's "
    "other agent, Steve, handles intelligence and content. I'll be active soon."
)

PHASE_1_FILE_RECEIVED = (
    "Got the file. I'm noting it, but I won't process it yet, since file handling "
    "comes online with Phase 2. For now, please hold onto your LinkedIn PDF and "
    "screenshots; I'll ask for them properly when we begin the Alchemist."
)

PHASE_1_STATUS = (
    "Right now I'm in standby mode. The Alchemist is being built and will go live "
    "shortly. When it does, I'll send a welcome sequence that explains the full "
    "process. No action needed from you until then."
)


def _handle_phase_1_default(slack_uid: str) -> str:
    return PHASE_1_INTRO


def _handle_off_topic(slack_uid: str) -> str:
    return PHASE_1_OFF_TOPIC


def _handle_file(slack_uid: str) -> str:
    return PHASE_1_FILE_RECEIVED


def _handle_status(slack_uid: str) -> str:
    return PHASE_1_STATUS


# ─── Top-level router ────────────────────────────────────────────────────────
def route(
    intent: str,
    slack_uid: str,
    message: str,
    history: List[Dict],
    files: Optional[List] = None,
) -> str:
    """
    Phase 1 router. Always returns a stub response that introduces Alex.
    Logs both inbound and outbound to alex_conversation_log.
    """
    # Ensure state exists
    state = _ensure_state(slack_uid)
    current_phase = state.get("current_phase", "welcome")
    current_step = state.get("current_step")

    # Log inbound
    _log(slack_uid, "inbound", message, intent, current_phase, current_step)

    # Phase 1: dispatch by intent to stub handlers
    if intent == "off_topic":
        response_md = _handle_off_topic(slack_uid)
    elif intent == "file_upload":
        response_md = _handle_file(slack_uid)
    elif intent == "status_question":
        response_md = _handle_status(slack_uid)
    else:
        # greeting, alchemist_response, general — all get the intro stub for now
        response_md = _handle_phase_1_default(slack_uid)

    # Convert Markdown to Slack mrkdwn before sending
    response = _to_slack_mrkdwn(response_md)

    # Log outbound
    _log(slack_uid, "outbound", response, intent, current_phase, current_step)

    return response
