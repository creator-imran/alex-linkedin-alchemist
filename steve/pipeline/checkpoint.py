"""
checkpoint.py — Pipeline State Manager
Steve saves phase state here so any crash can resume from last good phase.
Never loses a run to context overflow or process death.
"""

import json
import os
from datetime import datetime

CHECKPOINT_FILE = os.path.join(
    os.path.dirname(__file__), "..", "workspace", "checkpoint.json"
)

PHASES = [
    "idle",
    "plan",
    "task",
    "build",
    "test",
    "heal",
    "analyse",
    "write",
    "close",
    "done",
    "needs_input",
]


def save(phase: str, meta: dict = None):
    """Save current pipeline phase to checkpoint file."""
    state = {
        "phase": phase,
        "timestamp": datetime.utcnow().isoformat(),
        "meta": meta or {},
    }
    os.makedirs(os.path.dirname(CHECKPOINT_FILE), exist_ok=True)
    with open(CHECKPOINT_FILE, "w") as f:
        json.dump(state, f, indent=2)


def load() -> dict:
    """Load last saved checkpoint. Returns idle state if no checkpoint exists."""
    if not os.path.exists(CHECKPOINT_FILE):
        return {"phase": "idle", "timestamp": None, "meta": {}}
    with open(CHECKPOINT_FILE, "r") as f:
        return json.load(f)


def clear():
    """Clear checkpoint after a successful run completes."""
    if os.path.exists(CHECKPOINT_FILE):
        os.remove(CHECKPOINT_FILE)


def current_phase() -> str:
    """Return just the current phase name."""
    return load().get("phase", "idle")
