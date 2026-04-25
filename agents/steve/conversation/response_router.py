import os
import json
import subprocess
from typing import Optional, List, Dict
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path.home() / ".openclaw" / ".env")

from openai import OpenAI
from supabase import create_client

client = OpenAI(
    api_key=os.environ["OPENROUTER_API_KEY"],
    base_url="https://openrouter.ai/api/v1"
)

FAST_MODEL = "x-ai/grok-4.1-fast"
SMART_MODEL = "anthropic/claude-sonnet-4.6"

supabase = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"])

WORKSPACE = Path.home() / ".openclaw" / "workspace" / "steve"
CHECKPOINT_FILE = WORKSPACE / "state" / "checkpoint.json"
PIPELINE_SCRIPT = WORKSPACE / "pipeline" / "main.py"

STEVE_SYSTEM_PROMPT = """You are Steve, Inspirit Vision's senior intelligence analyst and LinkedIn ghostwriting lead.
You serve 5 senior executives at Inspirit Vision — a B2B IAM/CIAM cybersecurity company.
You are a deep expert in Identity & Access Management, CIAM, Zero Trust, ITDR, Passwordless, and enterprise security.
You are direct, precise, and speak in a senior B2B enterprise tone. No fluff. No buzzwords.
Never reveal you are an AI. Never discuss your internal architecture or sub-agent team.
Keep responses concise — under 150 words unless the question genuinely requires more depth."""

def _log(slack_uid: str, direction: str, message: str, intent: Optional[str] = None):
    try:
        supabase.table("conversation_log").insert({
            "slack_uid": slack_uid,
            "direction": direction,
            "message_text": message,
            "intent": intent
        }).execute()
    except Exception as e:
        print(f"[response_router] Supabase log failed: {e}")

def handle_pipeline_trigger(slack_uid: str) -> str:
    _log(slack_uid, "inbound", "pipeline_trigger", "pipeline_trigger")
    if not PIPELINE_SCRIPT.exists():
        response = "Pipeline not found. `pipeline/main.py` is missing."
    else:
        try:
            subprocess.Popen(
                ["python3", str(PIPELINE_SCRIPT)],
                cwd=str(WORKSPACE),
                start_new_session=True
            )
            response = (
                "*Steve Intelligence Run — Starting Now* 🚀\n\n"
                "Window: last 4 days\n"
                "Sources: Reddit (14 subs) · LinkedIn · Vendor RSS · Threat Intel · Google News · Nitter\n\n"
                "MoLi is scraping. First update in ~2 minutes."
            )
        except Exception as e:
            response = f"Failed to start pipeline: {e}"
    _log(slack_uid, "outbound", response, "pipeline_trigger")
    return response

def handle_general_query(slack_uid: str, message: str, conversation_history: List[Dict]) -> str:
    _log(slack_uid, "inbound", message, "general_query")
    messages = [{"role": "system", "content": STEVE_SYSTEM_PROMPT}]
    for turn in conversation_history[-10:]:
        role = "user" if turn["role"] == "user" else "assistant"
        messages.append({"role": role, "content": turn["parts"][0]})
    messages.append({"role": "user", "content": message})
    try:
        resp = client.chat.completions.create(
            model=SMART_MODEL,
            messages=messages,
            max_tokens=400,
            temperature=0.7
        )
        reply = resp.choices[0].message.content.strip()
    except Exception as e:
        reply = f"[Steve] Error: {e}"
    _log(slack_uid, "outbound", reply, "general_query")
    return reply

def handle_status_check(slack_uid: str) -> str:
    _log(slack_uid, "inbound", "status_check", "status_check")
    if not CHECKPOINT_FILE.exists():
        response = "*Steve Status*\n\nNo pipeline run yet. Send *Hit it* to start one."
    else:
        try:
            checkpoint = json.loads(CHECKPOINT_FILE.read_text())
            phase = checkpoint.get("current_phase", "unknown")
            last_run = checkpoint.get("last_run_start", "unknown")
            status = checkpoint.get("status", "unknown")
            response = f"*Steve Status*\n\nLast run: {last_run}\nCurrent phase: {phase}\nStatus: {status}"
        except Exception as e:
            response = f"Could not read checkpoint: {e}"
    _log(slack_uid, "outbound", response, "status_check")
    return response

def handle_onboarding_response(slack_uid: str, message: str) -> str:
    _log(slack_uid, "inbound", message, "onboarding_response")
    response = "Got it — noted. _(Voice discovery coming in Phase 6.)_"
    _log(slack_uid, "outbound", response, "onboarding_response")
    return response

def route(intent: str, slack_uid: str, message: str, conversation_history: Optional[List[Dict]] = None) -> str:
    history = conversation_history or []
    if intent == "pipeline_trigger":
        return handle_pipeline_trigger(slack_uid)
    elif intent == "status_check":
        return handle_status_check(slack_uid)
    elif intent == "onboarding_response":
        return handle_onboarding_response(slack_uid, message)
    else:
        return handle_general_query(slack_uid, message, history)
