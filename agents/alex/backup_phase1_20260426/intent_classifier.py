"""
Alex — Intent Classifier (Build Phase 1)
=========================================
Classifies inbound DMs to Alex into one of a small intent set.

Phase 1 intent set:
  - greeting           : First contact, hello, hi, etc. (will trigger Welcome Sequence in Phase 2)
  - alchemist_response : Likely answering an Alchemist question (Phase 2+)
  - file_upload        : Message contains attached files
  - status_question    : "Where are we / what's next / how much longer"
  - off_topic          : Not Alchemist-related, not status — Alex politely redirects
  - general            : Catch-all default

Uses Grok 4.1 Fast via OpenRouter for speed and cost (1-word output, classification only).
"""

import os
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

- greeting: First contact or simple greetings. Examples: "hi", "hello", "hey alex", "good morning", "ready to start"
- alchemist_response: User appears to be answering a structured Alchemist question. Examples: "A", "B", "F - my own answer is...", "let me write my own", a substantive paragraph that reads like a profile-discovery answer
- file_upload: User explicitly mentions uploading or sharing a file, screenshot, PDF, or image
- status_question: User is asking where they are in the process, how long it takes, what's next. Examples: "where are we", "how much longer", "what's next", "status", "how many phases left"
- off_topic: User is asking about IAM, security, Steve's work, intelligence reports, or anything not directly about their LinkedIn profile or the Alchemist process
- general: Anything else that doesn't fit the above

Reply with ONLY the intent label. No explanation. No punctuation."""


def classify(message: str, has_files: bool = False) -> str:
    """
    Classify a message. If files are attached, short-circuit to file_upload
    regardless of message text — file uploads are unambiguous.
    """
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
        print(f"[alex.intent_classifier] Error: {e}")
        return "general"
