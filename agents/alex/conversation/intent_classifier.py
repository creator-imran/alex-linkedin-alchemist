"""
Alex — Intent Classifier (Build Phase 2)
==========================================
Same as Phase 1 with one change: we don't actually use the intent for routing
in Phase 2. The phase state machine drives routing. Intent is logged for
analytics only, plus the file_upload short-circuit which is operationally useful.

We keep the classifier in place because Phase 3+ (Audit, Positioning, Rewrites)
may reintroduce intent-based branching for certain off-SOP requests.
"""

import os

from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path.home() / ".openclaw" / ".env")
from openai import OpenAI

MODEL = "anthropic/claude-sonnet-4.6"

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
)

INTENTS = [
    "greeting",
    "alchemist_response",
    "file_upload",
    "status_question",
    "off_topic",
    "general",
]

SYSTEM = """You are an intent classifier for Alex, Inspirit Vision's Executive Interface Agent.

Alex runs a structured 5-phase LinkedIn coaching system called The Alchemist with senior executives via Slack DM.

Classify the user message into exactly one of these intents:

- greeting: First contact or simple greetings
- alchemist_response: User appears to be answering a structured question (single letter A/B/C/D/E/F, or a substantive answer)
- file_upload: User explicitly mentions uploading or sharing a file
- status_question: User asking where they are, how long, what's next
- off_topic: Anything not about their LinkedIn profile or the Alchemist
- general: Anything else

Reply with ONLY the intent label."""


def classify(message: str, has_files: bool = False) -> str:
    if has_files:
        return "file_upload"
    if not message or not message.strip():
        return "general"

    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": message},
            ],
            max_tokens=10,
            temperature=0,
        )
        intent = resp.choices[0].message.content.strip().lower()
        return intent if intent in INTENTS else "general"
    except Exception as e:
        print(f"[alex.intent_classifier] error: {e}")
        return "general"
