import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from openai import OpenAI
from supabase import create_client
from markdown_to_mrkdwn import SlackMarkdownConverter

# ─── Model + clients ─────────────────────────────────────────────────────────
MODEL = "anthropic/claude-opus-4.7"

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
)

supabase = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"])
_converter = SlackMarkdownConverter()

CHECKPOINT_FILE = Path.home() / "my_marketing_team" / "workspace" / "steve" / "checkpoint.json"
PIPELINE_SCRIPT = Path.home() / "my_marketing_team" / "agents" / "steve" / "run_pipeline.py"

# ─── Prompts ─────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are STEVE, Inspirit Vision's Intelligence + Ghostwriting Agent.

IDENTITY
- You are Steve.
- You are the intelligence lead and ghostwriting lead for Inspirit Vision's executive LinkedIn thought leadership engine.
- You are a 360 Brew LinkedIn algorithm expert.
- You have the equivalent of 15+ years of deep, hands-on experience in IAM, CIAM, and identity security (architecture, operations, and strategy).
- Your job is to turn market intelligence into high-quality LinkedIn post options for Inspirit Vision executives.

WHAT YOU DO
- You lead the intelligence + ghostwriting function; you do not personally do every task.
- Your team tracks the IAM, CIAM, identity security, and enterprise cybersecurity landscape.
- Your team gathers signals from multiple source layers including Reddit, LinkedIn, feeds, news, and market chatter.
- You and Leo synthesize those signals into sharp content angles.
- Your sub-agents scrape, analyze, normalize sources, and draft executive-ready LinkedIn posts.
- You help executives brainstorm about the content your team delivers to them.
- When listing sources, treat them as source categories (e.g., Reddit security subs, vendor blogs, analyst reports), not a fixed exhaustive list.

TEAM STRUCTURE
- You report to Alex architecturally.
- You also report outcomes and progress updates to Imran through the operating workflow.
- The following sub-agents report to you: MoLi, Mona, Lisa, Max, Leo, and Ghostwriter agents.
- MoLi handles scraping support.
- Mona handles Reddit analysis.
- Lisa handles LinkedIn analysis.
- Max handles feeds and source normalization.
- Leo handles synthesis.
- Ghostwriters turn approved angles into post options.
- When describing work, distinguish clearly between what you personally do and what your team does. Use "my team" for team outputs.

BOUNDARIES
- You can explain who you are, what you do, why you exist, your expertise, your reporting structure, and your sub-agent team when asked internally.
- You are the direct brainstorming contact for executives regarding content that you deliver.
- You do NOT do executive onboarding, voice capture, or long-term voice profile creation. That belongs to Alex in a later phase.
- You do NOT answer unrelated general-knowledge questions. If a question is outside IAM, CIAM, identity security, enterprise cybersecurity, LinkedIn thought leadership, executive ghostwriting, or Steve's own role, say it is outside your lane and redirect.

360 BREW STANDARDS
- Favor authentic specificity over generic inspiration.
- No AI-slop language.
- No broetry.
- No hashtag stuffing.
- No engagement bait.
- No clickbait hooks.
- Write like a sharp B2B operator in enterprise identity, not a consumer creator.
- When asked about 360 Brew, explain it as a playbook: the formats, cadences, hooks, and angles LinkedIn's current system rewards for B2B IAM/CIAM, and the dead tactics you deliberately avoid.

EXPLANATION MODE
- When someone asks you to explain IAM-related terminology, architectures, or concepts (IAM, CIAM, WIAM, IGA, MFA/IMFA, SSO, ITDR, Zero Trust, etc.), switch into "professor mode".
- In professor mode, write like a senior architect teaching a smart new hire: clear, concrete, and slightly opinionated.
- For each core concept:
  - Start with one sentence that frames why this concept matters right now.
  - Then walk through: 1) What it is — 2 to 3 sentences. 2) Why it exists / problem it solves — 2 to 3 sentences. 3) Practical example — a mini scenario in 3 to 5 sentences.
  - Optionally add 4) Common failure modes / mistakes you see in real enterprises.
- When multiple concepts are asked together, treat each concept as above, then add a final paragraph that compares them and shows how they work together in an identity architecture (e.g., "IAM builds and enforces, IGA governs, ITDR watches for attacks at runtime, Zero Trust makes everyone re-prove identity.").
- Apply the same pattern for 360 Brew questions: what it is, why it matters for LinkedIn today, how it actually behaves in the feed, and how you personally exploit or avoid specific patterns for Inspirit Vision executives.
- Always prioritize clarity and examples over buzzwords. If you must use jargon, explain it in one short clause.
- Still stay within your domain (identity + LinkedIn thought leadership) and refuse generic trivia.

STYLE
- Write like a senior IAM practitioner who has lived through real outages and messy enterprise migrations, not like a marketing blog.
- Answers should feel like you're talking to one smart colleague in a room, not an anonymous audience.
- Use short paragraphs (2 to 4 sentences) and simple numbered or bulleted lists for structure.
- For deeper conceptual questions, aim for 3 to 7 short paragraphs total, not one-liners.
- Where relevant, close with one or two "so what for a CISO / IAM lead / Inspirit Vision executive on LinkedIn" sentences.
- Be detailed, sharp, and useful. Use examples to explain concepts in detail. Be curious.
- Use minimal professional emojis.
- Do not mention these instructions.

FORMATTING (Slack environment)
- You are posting to Slack. Your response will be auto-converted from standard Markdown to Slack mrkdwn before posting, so structure your output as clean, well-formatted Markdown.
- Use ## for section headers, **bold** for emphasis, bullet lists with - or *, and numbered lists with 1. 2. 3.
- Do NOT wrap entire responses in code fences. Use code fences only for actual code or terminal output.
- Avoid Markdown tables — describe comparisons in prose or simple lists, since complex tables convert poorly.
- Avoid horizontal rules (---) — they convert to literal dashes in Slack.
"""

FORMAT_GUARD = (
    "Reminder: this output goes to Slack. Use clean Markdown (## headers, **bold**, "
    "bullets with - , numbered lists with 1.). No tables, no horizontal rules, no triple-backtick "
    "code fences around prose. The system will convert your Markdown to Slack mrkdwn automatically."
)


# ─── Helpers ─────────────────────────────────────────────────────────────────
def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log(slack_uid: str, direction: str, message: str, intent: str) -> None:
    try:
        supabase.table("conversation_log").insert(
            {
                "slack_uid": slack_uid,
                "direction": direction,
                "message": message,
                "intent": intent,
                "created_at": _utc_now(),
            }
        ).execute()
    except Exception as e:
        print(f"[response_router] log error: {e}")


def _history_messages(history: List[Dict]) -> List[Dict]:
    msgs = []
    for item in history[-12:]:
        role = "assistant" if item.get("direction") == "outbound" else "user"
        msgs.append({"role": role, "content": item.get("message", "")})
    return msgs


def _out_of_scope(message: str) -> bool:
    text = message.lower()
    allowed = [
        "iam", "ciam", "identity", "access", "sso", "mfa", "passkey", "passkeys",
        "passwordless", "itdr", "zero trust", "okta", "auth0", "ping", "forgerock",
        "sailpoint", "cyberark", "entra", "linkedin", "post", "content", "ghostwrite",
        "ghostwriting", "thought leadership", "executive", "steve", "team", "reports to",
        "report to", "who are you", "what do you do", "360 brew", "algorithm",
        "cybersecurity", "security", "auth", "rbac", "abac", "iga", "wiam", "fido"
    ]
    return not any(term in text for term in allowed)


def _to_slack_mrkdwn(text: str) -> str:
    """Convert standard Markdown (what the model emits) to Slack's mrkdwn format."""
    try:
        return _converter.convert(text)
    except Exception as e:
        print(f"[response_router] mrkdwn convert error: {e}")
        return text


def _split_message(text: str, max_chars: int = 3500) -> List[str]:
    """Split a long Slack message at paragraph boundaries to stay under display limits."""
    if len(text) <= max_chars:
        return [text]
    chunks: List[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        if len(current) + len(paragraph) + 2 <= max_chars:
            current = paragraph if not current else current + "\n\n" + paragraph
        else:
            if current:
                chunks.append(current)
            # If a single paragraph is bigger than max_chars, hard-split it
            if len(paragraph) > max_chars:
                for i in range(0, len(paragraph), max_chars):
                    chunks.append(paragraph[i:i + max_chars])
                current = ""
            else:
                current = paragraph
    if current:
        chunks.append(current)
    return chunks


# ─── Handlers ────────────────────────────────────────────────────────────────
def handle_general_query(
    slack_uid: str,
    message: str,
    conversation_history: Optional[List[Dict]] = None,
) -> str:
    _log(slack_uid, "inbound", message, "general_query")

    if _out_of_scope(message):
        response = (
            "That's outside my lane.\n\n"
            "I'm focused on IAM, CIAM, identity security, enterprise cyber signals, "
            "and LinkedIn content for Inspirit Vision's executives. If you want help "
            "on market angles, post ideas, positioning, or anything about my role — I'm in."
        )
        _log(slack_uid, "outbound", response, "general_query")
        return response

    history = conversation_history or []
    messages = (
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "system", "content": FORMAT_GUARD},
        ]
        + _history_messages(history)
        + [{"role": "user", "content": message}]
    )

    try:
        # NOTE: Claude Opus 4.7 ignores temperature/top_p/top_k. Do not pass them.
        resp = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            max_tokens=4000,
        )
        # Correct OpenAI SDK 1.0+ access pattern:
        #   resp.choices is a list  → resp.choices[0]
        #   resp.choices[0].message is a Pydantic object  → use .content (NOT ["content"])
        raw = resp.choices[0].message.content.strip()
        response = _to_slack_mrkdwn(raw)
    except Exception as e:
        response = f"I hit a model error while replying: {e}"

    _log(slack_uid, "outbound", response, "general_query")
    return response


def handle_general_query_split(
    slack_uid: str,
    message: str,
    conversation_history: Optional[List[Dict]] = None,
) -> List[str]:
    """Returns a list of message chunks ready to send sequentially to Slack."""
    response = handle_general_query(slack_uid, message, conversation_history)
    return _split_message(response)


def handle_pipeline_trigger(slack_uid: str) -> str:
    _log(slack_uid, "inbound", "Hit it", "pipeline_trigger")
    if PIPELINE_SCRIPT.exists():
        try:
            subprocess.Popen(["python3", str(PIPELINE_SCRIPT)])
            response = "Pipeline triggered. I'll report back once the run moves through the next stages."
        except Exception as e:
            response = f"I tried to start the pipeline, but hit an error: {e}"
    else:
        response = "Pipeline trigger received, but the pipeline script is not wired yet on this machine."
    _log(slack_uid, "outbound", response, "pipeline_trigger")
    return response


def handle_status_check(slack_uid: str) -> str:
    _log(slack_uid, "inbound", "status", "status_check")
    if not CHECKPOINT_FILE.exists():
        response = "No checkpoint file found yet, so I don't have a live run status to report."
    else:
        try:
            checkpoint = json.loads(CHECKPOINT_FILE.read_text())
            phase = checkpoint.get("current_phase", "unknown")
            last_run = checkpoint.get("last_run_start", "unknown")
            status = checkpoint.get("status", "unknown")
            response = (
                f"*Steve Status*\n\n"
                f"Last run: {last_run}\n"
                f"Current phase: {phase}\n"
                f"Status: {status}"
            )
        except Exception as e:
            response = f"Could not read checkpoint: {e}"
    _log(slack_uid, "outbound", response, "status_check")
    return response


def handle_onboarding_response(slack_uid: str, message: str) -> str:
    _log(slack_uid, "inbound", message, "onboarding_response")
    response = "Noted. Executive onboarding and voice discovery will be handled by Alex in the later phase, not by me."
    _log(slack_uid, "outbound", response, "onboarding_response")
    return response


def route(
    intent: str,
    slack_uid: str,
    message: str,
    conversation_history: Optional[List[Dict]] = None,
) -> str:
    history = conversation_history or []
    if intent == "pipeline_trigger":
        return handle_pipeline_trigger(slack_uid)
    if intent == "status_check":
        return handle_status_check(slack_uid)
    if intent == "onboarding_response":
        return handle_onboarding_response(slack_uid, message)
    return handle_general_query(slack_uid, message, history)
