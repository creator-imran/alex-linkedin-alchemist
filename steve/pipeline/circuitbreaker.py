"""
circuitbreaker.py — Per-Tool Circuit Breaker
Tracks failure counts per source tool.
States: CLOSED (healthy) → OPEN (failed, skip) → HALF_OPEN (retry allowed)
Prevents cascading failures from taking down the entire pipeline.
"""

import json
import os
from datetime import datetime, timedelta

CIRCUIT_FILE = os.path.join(
    os.path.dirname(__file__), "..", "workspace", "circuit_states.json"
)

# Thresholds
FAILURE_THRESHOLD = 3       # failures before OPEN
RECOVERY_TIMEOUT  = 3600    # seconds before HALF_OPEN retry (1 hour)

TOOLS = ["reddit", "linkedin", "threat_intel", "vendor_rss",
         "analyst_rss", "standards", "nitter", "google_news"]


def _load() -> dict:
    if not os.path.exists(CIRCUIT_FILE):
        return {tool: {"state": "CLOSED", "failures": 0, "opened_at": None}
                for tool in TOOLS}
    with open(CIRCUIT_FILE, "r") as f:
        return json.load(f)


def _save(states: dict):
    os.makedirs(os.path.dirname(CIRCUIT_FILE), exist_ok=True)
    with open(CIRCUIT_FILE, "w") as f:
        json.dump(states, f, indent=2)


def is_open(tool: str) -> bool:
    """Returns True if tool circuit is OPEN (skip this tool)."""
    states = _load()
    s = states.get(tool, {"state": "CLOSED"})

    if s["state"] == "CLOSED":
        return False

    if s["state"] == "OPEN":
        # Check if recovery timeout has passed → move to HALF_OPEN
        if s.get("opened_at"):
            opened = datetime.fromisoformat(s["opened_at"])
            if datetime.utcnow() - opened > timedelta(seconds=RECOVERY_TIMEOUT):
                s["state"] = "HALF_OPEN"
                states[tool] = s
                _save(states)
                return False  # Allow one retry
        return True

    if s["state"] == "HALF_OPEN":
        return False  # Allow retry

    return False


def record_success(tool: str):
    """Reset circuit to CLOSED on successful call."""
    states = _load()
    states[tool] = {"state": "CLOSED", "failures": 0, "opened_at": None}
    _save(states)


def record_failure(tool: str) -> str:
    """Record a failure. Returns new state: CLOSED, OPEN, or HALF_OPEN."""
    states = _load()
    s = states.get(tool, {"state": "CLOSED", "failures": 0, "opened_at": None})
    s["failures"] = s.get("failures", 0) + 1

    if s["failures"] >= FAILURE_THRESHOLD or s["state"] == "HALF_OPEN":
        s["state"] = "OPEN"
        s["opened_at"] = datetime.utcnow().isoformat()
    
    states[tool] = s
    _save(states)
    return s["state"]


def get_all_states() -> dict:
    """Return all circuit states for Telegram status report."""
    return _load()


def reset_all():
    """Reset all circuits to CLOSED. Used after manual Imran intervention."""
    states = {tool: {"state": "CLOSED", "failures": 0, "opened_at": None}
              for tool in TOOLS}
    _save(states)
