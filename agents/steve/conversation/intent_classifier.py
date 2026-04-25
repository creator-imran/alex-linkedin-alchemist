import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path.home() / ".openclaw" / ".env")

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["OPENROUTER_API_KEY"],
    base_url="https://openrouter.ai/api/v1"
)
MODEL = "x-ai/grok-4.1-fast"

INTENTS = ["pipeline_trigger", "status_check", "onboarding_response", "general_query"]

SYSTEM = """You are an intent classifier for Steve, an AI agent.
Classify the user message into exactly one of these intents:
- pipeline_trigger: user wants to start the intelligence run (e.g. "Hit it", "run", "start", "go", "launch")
- status_check: user asking about current run status (e.g. "status", "what's happening", "where are you")
- onboarding_response: user is answering onboarding/voice discovery questions
- general_query: anything else — questions, chat, requests for help

Reply with ONLY the intent label. No explanation. No punctuation."""

def classify(message: str) -> str:
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": message}
            ],
            max_tokens=10,
            temperature=0
        )
        intent = resp.choices[0].message.content.strip().lower()
        return intent if intent in INTENTS else "general_query"
    except Exception as e:
        print(f"[intent_classifier] Error: {e}")
        return "general_query"
