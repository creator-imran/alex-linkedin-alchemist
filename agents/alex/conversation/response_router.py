"""
Alex — Response Router (Build Phase 2)
=======================================
Real router. Dispatches every inbound message based on the exec's current
phase in alchemist_state. Replaces the Phase 1 stub completely.

Phase coverage:
  - welcome              → trigger welcome cascade (returns LIST of 5 messages)
  - awaiting_assets      → handle PDF/URL collection
  - phase_0_dim_*        → run Phase 0 handler
  - phase_0_synthesis_*  → run Phase 0 handler (synthesis confirmation)
  - phase_0_complete     → polite "next phase coming soon" message
  - anything else        → fallback to a generic Alex response

The router NEVER calls the LLM directly. All LLM calls happen inside the
phase-specific handlers, which know what prompt to assemble.
"""

import os

from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path.home() / ".openclaw" / ".env")
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional, Union

from openai import OpenAI
from supabase import create_client
from markdown_to_mrkdwn import SlackMarkdownConverter

# Make sibling modules importable when run via launchd (PYTHONPATH set in plist)
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ALEX_ROOT = os.path.dirname(_THIS_DIR)  # parent of conversation/
sys.path.insert(0, _ALEX_ROOT)
sys.path.insert(0, os.path.join(_ALEX_ROOT, "alchemist"))
sys.path.insert(0, os.path.join(_ALEX_ROOT, "alchemist", "handlers"))
sys.path.insert(0, os.path.join(_ALEX_ROOT, "ingestion"))

from phase_state import get_state, ensure_state, update_state, transition_to
from session_data import write_data, read_data, get_phase_0_progress
from handlers.welcome_cascade import (
    get_welcome_cascade,
    get_welcome_delay_seconds,
    handle_assets_turn,
)
from handlers.phase_0_psychologist import handle_phase_0_turn
from handlers.phase_1_audit import handle_phase_1_turn
from handlers.phase_2_positioning import handle_phase_2_turn
from handlers.phase_3_rewrites import handle_phase_3_turn
from handlers.phase_4_iteration import handle_phase_4_turn
from handlers.phase_5_deliverables import handle_phase_5_turn
from asset_handler import ingest_files, extract_linkedin_url


# ─── Clients ─────────────────────────────────────────────────────────────────
MODEL = "anthropic/claude-sonnet-4.6"

openai_client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
)

supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_KEY"],
)

_converter = SlackMarkdownConverter()


# ─── Helpers (kept compatible with Phase 1 imports) ──────────────────────────
def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_slack_mrkdwn(text: str) -> str:
    try:
        return _converter.convert(text)
    except Exception as e:
        print(f"[alex.response_router] mrkdwn convert error: {e}")
        return text


def ensure_exec_profile(slack_uid: str) -> None:
    """Ensure exec_profiles row. Same as Phase 1."""
    try:
        existing = (
            supabase.table("exec_profiles")
            .select("slack_uid")
            .eq("slack_uid", slack_uid)
            .execute()
        )
        if existing.data:
            return
        supabase.table("exec_profiles").insert({
            "slack_uid": slack_uid,
            "alchemist_status": "in_progress",
            "alchemist_started_at": _utc_now(),
        }).execute()
        print(f"[alex.response_router] Created exec_profiles for {slack_uid}")
    except Exception as e:
        print(f"[alex.response_router] ensure_exec_profile note: {e}")


def _log(
    slack_uid: str,
    direction: str,
    message: str,
    intent: str,
    phase: Optional[str] = None,
    step: Optional[str] = None,
) -> None:
    try:
        supabase.table("alex_conversation_log").insert({
            "slack_uid": slack_uid,
            "direction": direction,
            "message": message[:8000],  # safety cap
            "intent": intent,
            "phase_at_time": phase,
            "step_at_time": step,
            "created_at": _utc_now(),
        }).execute()
    except Exception as e:
        print(f"[alex.response_router] log error: {e}")


def get_history(slack_uid: str, limit: int = 20) -> List[Dict]:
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


# ─── Top-level router ────────────────────────────────────────────────────────

def _quick_baseline_score(slack_uid: str, supabase, openai_client) -> str:
    """
    Quick LLM scoring pass on the raw LinkedIn PDF immediately after assets are
    uploaded. Returns a Slack-formatted score card or empty string on failure.
    Runs before Phase 0 so exec sees their starting point before HIP questions.
    """
    try:
        from session_data import read_data as _rd
        pdf_text = str(_rd(supabase, slack_uid, "linkedin_pdf_text") or "")
        if not pdf_text or len(pdf_text) < 100:
            return ""

        system = (
            "You are a LinkedIn profile analyst. Score the provided profile on "
            "360Brew algorithm principles. Output ONLY a Slack-formatted score card. "
            "No preamble, no explanation — just the card."
        )
        user = (
            "Score this LinkedIn profile across 5 sections. "
            "Use this exact Slack format and nothing else:\n\n"
            "*📊 Your current 360Brew profile score*\n\n"
            "> *Headline:* X/10 — [one-line reason]\n"
            "> *About:* X/10 — [one-line reason]\n"
            "> *Skills:* X/10 — [one-line reason]\n"
            "> *Experience:* X/10 — [one-line reason]\n"
            "> *Featured:* X/10 — [one-line reason]\n\n"
            "> *Overall:* XX/50\n\n"
            "_This is your starting point. By the end of Phase 3, every section "
            "will be rewritten. We will score again after to show the delta._\n\n"
            f"Profile:\n{pdf_text[:4000]}"
        )
        resp = openai_client.chat.completions.create(
            model="anthropic/claude-sonnet-4.6",
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=400,
        )
        result = (resp.choices[0].message.content or "").strip()
        # Store scores for Phase 4 delta comparison
        from session_data import write_data as _wd
        _wd(supabase, slack_uid, "phase_0_pre", "phase_1_baseline_card",
            result, confirmed=True)
        return result
    except Exception as e:
        print(f"[alex.router] quick_baseline_score error: {e}")
        return ""


def route(
    intent: str,
    slack_uid: str,
    message: str,
    history: List[Dict],
    files: Optional[List] = None,
) -> Union[str, List[str], Dict]:
    """
    Dispatch a turn. Returns:
      - str: a single message to send
      - List[str]: cascade of messages to send with delay between them
      - Dict: {'cascade': [...], 'delay_seconds': float} — explicit cascade format

    The slack_listener inspects the return type and behaves accordingly.
    """
    state = ensure_state(supabase, slack_uid)
    current_phase = state.get("current_phase", "welcome")
    current_step = state.get("current_step")

    # Log inbound
    _log(slack_uid, "inbound", message or "(file upload only)", intent, current_phase, current_step)

    # ── 1. Asset ingestion: if files were uploaded, process them BEFORE phase routing
    asset_summary = {"pdf_received": False, "screenshot_count": 0, "extracted_text": None, "extracted_name": None}
    if files:
        bot_token = os.environ.get("ALEX_SLACK_BOT_TOKEN", "")
        try:
            asset_summary = ingest_files(slack_uid, files, supabase, bot_token)
            print(f"[alex.response_router] ingested files: {asset_summary}")
        except Exception as e:
            print(f"[alex.response_router] ingest_files error: {e}")

    # ── 2. Phase dispatch
    response: Union[str, List[str], Dict] = ""

    if current_phase == "welcome":
        cascade = get_welcome_cascade(slack_uid, supabase)
        delay = get_welcome_delay_seconds()
        # Force transition — do not rely on welcome_cascade.py to do this
        try:
            supabase.table("alchemist_state").update({
                "current_phase": "awaiting_assets",
                "welcome_sent": True,
            }).eq("slack_uid", slack_uid).execute()
            print(f"[alex.response_router] Transitioned {slack_uid} welcome → awaiting_assets")
        except Exception as e:
            print(f"[alex.response_router] State transition error: {e}")
        response = {"cascade": cascade, "delay_seconds": delay}
        _log(slack_uid, "outbound", "(welcome cascade — 5 messages)", intent, "welcome", None)
        return response

    if current_phase == "awaiting_assets":
        text, _start_phase_0 = handle_assets_turn(
            slack_uid, message, asset_summary, supabase, openai_client,
        )
        response_md = text
        response = _to_slack_mrkdwn(response_md)
        _log(slack_uid, "outbound", response, intent, current_phase, current_step)

        # Asset gate just cleared: immediately generate Phase 0 Q1 and chain both messages
        if _start_phase_0:
            try:
                phase_0_text = handle_phase_0_turn(slack_uid, "", supabase, openai_client)
                phase_0_response = _to_slack_mrkdwn(phase_0_text)
                new_state = get_state(supabase, slack_uid) or {}
                _log(slack_uid, "outbound", phase_0_response, intent,
                     new_state.get("current_phase"), new_state.get("current_step"))
                # Build quick baseline score card
                _baseline_card = _quick_baseline_score(slack_uid, supabase, openai_client)
                _cascade = [response]
                if _baseline_card:
                    _cascade.append(_baseline_card)
                _cascade.append(phase_0_response)
                return {"cascade": _cascade, "delay_seconds": 2.0}
            except Exception as e:
                print(f"[alex.response_router] phase_0 chain error: {e}")
        return response

    # Phase 1 dispatch: phase_0_complete (first audit turn), audit in progress, or phase_1_complete
    # Phase 5 dispatch — returns dict with text + files (not just text)
    if current_phase in ("phase_4_complete", "phase_5_in_progress", "phase_5_complete"):
        msg_lower = (message or "").lower().strip()
        # Decline words — exec wants to wait, do not start Phase 5
        decline_words = ["no", "not yet", "wait", "stop", "later", "hold on", "nope"]
        is_decline = any(msg_lower == d or msg_lower.startswith(d + " ") for d in decline_words)

        # From phase_4_complete: any non-decline message triggers Phase 5
        # From phase_5_complete: re-deliver files
        # From phase_5_in_progress: ignore (avoid re-triggering during generation)
        should_trigger = False
        if current_phase == "phase_4_complete" and not is_decline:
            should_trigger = True
        elif current_phase == "phase_5_complete":
            should_trigger = True

        if should_trigger:
            try:
                result = handle_phase_5_turn(slack_uid, message, supabase, openai_client)
            except Exception as e:
                print(f"[alex.response_router] phase_5 error: {e}")
                import traceback; traceback.print_exc()
                result = {"text": "I hit an error in Phase 5. Tell Imran.", "files": []}

            # Phase 5 returns a dict with text + files
            text = _to_slack_mrkdwn(result.get("text", ""))
            files = result.get("files", [])
            new_state = get_state(supabase, slack_uid) or {}
            _log(slack_uid, "outbound", text, intent, new_state.get("current_phase"), None)
            # Return tuple (text, files) so listener knows to upload files
            return {"text": text, "files": files}

    # Phase 4 dispatch
    if current_phase in ("phase_3_complete", "phase_4_in_progress", "phase_4_complete"):
        try:
            _pr = handle_phase_4_turn(slack_uid, message, supabase, openai_client)
            if isinstance(_pr, list) or (isinstance(_pr, dict) and 'cascade' in _pr):
                _log(slack_uid, 'outbound', '(phase_4 cascade)', intent,
                     (get_state(supabase, slack_uid) or {}).get('current_phase'), None)
                return _pr
            text = _pr
        except Exception as e:
            print(f"[alex.response_router] phase_4 error: {e}")
            text = "I hit an error in Phase 4. Hold a moment and try again."
        response = _to_slack_mrkdwn(text)
        new_state = get_state(supabase, slack_uid) or {}
        _log(slack_uid, "outbound", response, intent, new_state.get("current_phase"), None)
        return response

    # Phase 3 dispatch
    if current_phase in ("phase_2_complete", "phase_3_in_progress", "phase_3_complete"):
        try:
            _pr = handle_phase_3_turn(slack_uid, message, supabase, openai_client)
            if isinstance(_pr, list) or (isinstance(_pr, dict) and 'cascade' in _pr):
                _log(slack_uid, 'outbound', '(phase_3 cascade)', intent,
                     (get_state(supabase, slack_uid) or {}).get('current_phase'), None)
                return _pr
            text = _pr
        except Exception as e:
            print(f"[alex.response_router] phase_3 error: {e}")
            text = "I hit an error in Phase 3. Hold a moment and try again."
        response = _to_slack_mrkdwn(text)
        new_state = get_state(supabase, slack_uid) or {}
        _log(slack_uid, "outbound", response, intent, new_state.get("current_phase"), None)
        return response

    # Phase 2 dispatch — must be BEFORE phase_1 block so phase_1_complete routes here
    if current_phase in ("phase_1_complete", "phase_1_audit_complete", "phase_2_positioning") or \
       current_phase.startswith("step_3") or \
       current_phase == "phase_2_complete":
        try:
            from handlers.phase_2_positioning import handle_phase_2_turn
            text = handle_phase_2_turn(slack_uid, message, supabase, openai_client)
        except Exception as e:
            print(f"[alex.response_router] phase_2 error: {e}")
            text = "I hit an error starting Phase 2. Hold a moment."
        response = _to_slack_mrkdwn(text)
        new_state = get_state(supabase, slack_uid) or {}
        _log(slack_uid, "outbound", response, intent, new_state.get("current_phase"), None)
        return response

    if current_phase == "phase_0_complete" or current_phase.startswith("phase_1_"):
        try:
            _ph1_result = handle_phase_1_turn(slack_uid, message, supabase, openai_client)
            # Cascade dict (all 3 batches) — pass through directly, skip _to_slack_mrkdwn
            if isinstance(_ph1_result, (list, dict)):
                new_state = get_state(supabase, slack_uid) or {}
                _log(slack_uid, "outbound", "(phase_1 cascade)", intent, new_state.get("current_phase"), None)
                return _ph1_result
            text = _ph1_result
        except Exception as e:
            print(f"[alex.response_router] phase_1 handler error: {e}")
            import traceback; traceback.print_exc()
            text = "I hit an error running the audit. Hold on a moment and try again."

        response = _to_slack_mrkdwn(text)
        new_state = get_state(supabase, slack_uid) or {}
        _log(slack_uid, "outbound", response, intent, new_state.get("current_phase"), new_state.get("current_step"))
        return response

    if current_phase.startswith("phase_0_dim_") or current_phase.startswith("phase_0_synthesis_"):
        try:
            text = handle_phase_0_turn(slack_uid, message, supabase, openai_client)
        except Exception as e:
            print(f"[alex.response_router] phase_0 handler error: {e}")
            text = "I hit a model error working on the next question. Hold on, give me a moment, and try again."

        response = _to_slack_mrkdwn(text)
        # Refresh state to get the *new* phase post-handler (handler may have transitioned)
        new_state = get_state(supabase, slack_uid) or {}
        _log(slack_uid, "outbound", response, intent, new_state.get("current_phase"), new_state.get("current_step"))
        return response

    # Phase 2 dispatch
    if current_phase == "phase_2_positioning" or current_phase.startswith("step_3") or current_phase == "phase_2_complete":
        try:
            text = handle_phase_2_turn(slack_uid, message, supabase, openai_client)
        except Exception as e:
            print(f"[alex.response_router] phase_2 error: {e}")
            text = "I hit an error. Hold a moment and try again."
        response = _to_slack_mrkdwn(text)
        new_state = get_state(supabase, slack_uid) or {}
        _log(slack_uid, "outbound", response, intent, new_state.get("current_phase"), new_state.get("current_step"))
        return response

    # Phase 3 dispatch
    if current_phase in ("phase_2_complete", "phase_3_rewrites", "phase_3_complete") or \
       (state.get("rewrite_step") or 0) >= 4 and current_phase not in ("phase_4_complete",):
        try:
            text = handle_phase_3_turn(slack_uid, message, supabase, openai_client)
        except Exception as e:
            print(f"[alex.response_router] phase_3 error: {e}")
            text = "I hit an error in Phase 3. Hold a moment."
        response = _to_slack_mrkdwn(text)
        new_state = get_state(supabase, slack_uid) or {}
        _log(slack_uid, "outbound", response, intent,
             new_state.get("current_phase"), None)
        return response

    # Fallback for anything else
    response = (
        "I'm not sure what to do with this. If you're trying to start over, tell Imran "
        "and he'll reset things on the back end."
    )
    _log(slack_uid, "outbound", response, intent, current_phase, current_step)
    return response
