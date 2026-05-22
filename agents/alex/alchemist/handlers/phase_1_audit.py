"""
Alex — Phase 1 Audit Handler (Build 3.5a — Compressed Batch Flow)
==================================================================
Three-batch dispatcher. Each batch is one Opus call producing multiple section
findings, which we then split and persist individually so downstream phases
read the same per-section data shape they would in the legacy flow.

State machine:
  Turn 1 (current_phase=phase_0_complete, audit_classification_done=false):
    Run Batch 1 (Classification + Headline). Set audit_section_index=1,
    audit_classification_done=true, current_phase='phase_1_audit_in_progress'.

  Turn 2 (current_phase=phase_1_audit_in_progress, audit_section_index=1):
    Run Batch 2 (About + Skills + Experience + Featured). Set
    audit_section_index=5.

  Turn 3 (current_phase=phase_1_audit_in_progress, audit_section_index=5):
    Run Batch 3 (Banner + Photo + Activity + Close). Set audit_section_index=9
    and current_phase='phase_1_complete'.

  Beyond: polite "Phase 2 starting now" gate.
"""

import os
import sys
import re
from typing import Dict, List, Tuple

from openai import OpenAI
from supabase import Client


_HANDLER_DIR = os.path.dirname(os.path.abspath(__file__))
_ALCHEMIST_DIR = os.path.dirname(_HANDLER_DIR)
sys.path.insert(0, _ALCHEMIST_DIR)
sys.path.insert(0, os.path.join(_ALCHEMIST_DIR, "audit"))


from phase_state import get_state, update_state, transition_to
from audit.findings_writer import (
    write_classification_diagnosis,
    write_section_finding,
    write_audit_complete,
)
from audit.audit_orchestrator import run_batch_1, run_batch_2, run_batch_3


# ─── Section splitting ──────────────────────────────────────────────────────
# Batches return text with sections separated by "──────────" (10 box-drawing
# horizontal lines). We split on this delimiter to extract individual section
# findings for persistence.

SECTION_DELIMITER = "──────────"


def _split_batch(text: str) -> List[str]:
    """Split a batch response into individual section blocks by delimiter."""
    parts = [p.strip() for p in text.split(SECTION_DELIMITER)]
    return [p for p in parts if p]


def handle_phase_1_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    openai_client: OpenAI,
) -> str:
    """Turn dispatcher. Returns the message to send to Slack."""
    state = get_state(supabase, slack_uid)
    if not state:
        return "Something's wrong on my side. Hold a moment."

    current_phase = state.get("current_phase")
    classification_done = bool(state.get("audit_classification_done"))
    section_index = int(state.get("audit_section_index") or 0)

    # ── Turn 1: phase_0_complete with classification not yet done → Batch 1
    if current_phase == "phase_0_complete" and not classification_done:
        return _run_batch_1(slack_uid, supabase, openai_client)

    # ── Turn 2: in_progress, sections 0-1 done → Batch 2
    if current_phase == "phase_1_audit_in_progress" and section_index < 5:
        return _run_batch_2(slack_uid, supabase, openai_client)

    # ── Turn 3: in_progress, sections 0-5 done → Batch 3 (final)
    if current_phase == "phase_1_audit_in_progress" and section_index >= 5 and section_index < 9:
        return _run_batch_3(slack_uid, supabase, openai_client)

    # ── Phase complete
    if current_phase == "phase_1_complete":
        return (
            "The 360Brew Audit is complete. Phase 2, Positioning Decisions, "
            "comes next. It begins automatically — no action needed."
        )

    return (
        "The audit is already complete. Phase 2 (Positioning Decisions) is next. "
        "Send any message to continue."
    )


# ─── Batch handlers ─────────────────────────────────────────────────────────
def _run_batch_1(slack_uid, supabase, openai_client):
    """Run all 3 audit batches and return as a list for auto-delivery.
    The Slack listener sends each message with a 2.5s delay between them.
    """
    # ── Batch 1: Classification + Headline ───────────────────────────────────
    print(f"[alex.phase_1] {slack_uid} running Batch 1 (Classification + Headline)")
    b1 = (
        "*Phase 1 of 5 · 360Brew Audit*\n\n"
        + _format_audit_batch(run_batch_1(supabase, slack_uid, openai_client))
    )
    parts1 = _split_batch(b1)
    if len(parts1) >= 1:
        write_classification_diagnosis(supabase, slack_uid, parts1[0])
    if len(parts1) >= 2:
        write_section_finding(supabase, slack_uid, "headline", parts1[1])
    update_state(supabase, slack_uid, {
        "current_phase": "phase_1_audit_in_progress",
        "audit_classification_done": True,
        "audit_section_index": 1,
    })

    # ── Batch 2: About + Skills + Experience + Featured ──────────────────────
    print(f"[alex.phase_1] {slack_uid} running Batch 2 (About/Skills/Exp/Featured)")
    b2 = _format_audit_batch(run_batch_2(supabase, slack_uid, openai_client))
    parts2 = _split_batch(b2)
    for i, key in enumerate(["about", "skills", "experience", "featured"]):
        if i < len(parts2):
            write_section_finding(supabase, slack_uid, key, parts2[i])
    update_state(supabase, slack_uid, {"audit_section_index": 2})

    # ── Batch 3: Banner + Photo + Activity + Close ───────────────────────────
    print(f"[alex.phase_1] {slack_uid} running Batch 3 (Banner/Photo/Activity/Close)")
    b3 = _format_audit_batch(run_batch_3(supabase, slack_uid, openai_client))
    parts3 = _split_batch(b3)
    for i, key in enumerate(["banner_topcard", "photo", "activity"]):
        if i < len(parts3):
            write_section_finding(supabase, slack_uid, key, parts3[i])
    update_state(supabase, slack_uid, {
        "current_phase": "phase_1_complete",
        "audit_section_index": 3,
    })

    # Phase 2 opening message — no user tap needed
    phase2_bridge = (
        "──────────\n\n"
        "*Phase 2 of 5 · Positioning Decisions*\n\n"
        "The audit is done. Now we lock three things before any rewriting begins: "
        "your positioning sentence, your named entity stack, and your tone. "
        "These become the structural backbone of every Phase 3 rewrite.\n\n"
        "Starting with the positioning sentence now."
    )

    # Extract and store baseline scores from Phase 1 audit findings
    _run_baseline_scoring(supabase, slack_uid)

    # Return cascade dict so router passes through without _to_slack_mrkdwn
    return {"cascade": [b1, b2, b3, phase2_bridge], "delay_seconds": 3.0}



def _run_baseline_scoring(supabase, slack_uid) -> None:
    """
    Extract baseline 360Brew scores from Phase 1 severity labels.
    No LLM call — parses Severity: critical/high/medium/low from audit findings.
    Stores as JSON under phase_1_baseline_scores for Phase 4 delta display.

    Severity → score mapping:
      critical → 2/10   (structurally broken)
      high     → 4/10   (significant gap)
      medium   → 6/10   (present but underperforming)
      low      → 8/10   (minor issue)
      none     → 7/10   (default — no severity label found)
    """
    import json as _json
    from session_data import read_data as _rd, write_data as _wd
    _SEVERITY_SCORES = {"critical": 2, "high": 4, "medium": 6, "low": 8}
    _SECTIONS = ["headline", "about", "skills", "experience", "featured"]
    _scores = {}
    for _sec in _SECTIONS:
        _finding = str(_rd(supabase, slack_uid, f"phase_1_section_{_sec}") or "")
        _fl = _finding.lower()
        _score = 7  # default when no severity label
        for _label, _val in _SEVERITY_SCORES.items():
            if f"severity: {_label}" in _fl or f"*{_label}*" in _fl or f"severity:{_label}" in _fl:
                _score = _val
                break
        _scores[_sec] = _score
    _wd(supabase, slack_uid, "phase_1_5", "phase_1_baseline_scores",
               _json.dumps(_scores), confirmed=True)
    print(f"[alex.phase_1] baseline scores stored: {_scores}")


def _format_audit_batch(text: str) -> str:
    """
    Post-process audit batch output to add:
    1. Emoji severity badges (F2): Severity: critical → 🔴 *Severity: Critical*
    2. Bold section headers (F1): "Headline\n\n" → "*Headline*\n──────────\n\n"
    """
    import re as _re

    # F2 — Severity badges
    _BADGES = {
        "critical": "🔴 *Severity: Critical*",
        "high":     "🟠 *Severity: High*",
        "medium":   "🟡 *Severity: Medium*",
        "low":      "🟢 *Severity: Low*",
    }
    for _level, _badge in _BADGES.items():
        # Match "Severity: X" (case-insensitive, optional asterisks)
        text = _re.sub(
            rf"\*?Severity:\*?\s*\*?{_level}\*?",
            _badge,
            text,
            flags=_re.IGNORECASE,
        )

    # F1 — Bold known section headers that appear at the start of a line
    _SECTION_NAMES = [
        "Headline", "About Section", "About", "Skills Section", "Skills",
        "Experience Section", "Experience", "Featured Section", "Featured",
        "Banner and Top Card", "Banner", "Profile Photo", "Photo",
        "Activity and Recent Posts", "Activity",
    ]
    for _name in _SECTION_NAMES:
        # Match section name on its own line (not already bolded)
        text = _re.sub(
            rf"^(?!\*)({_re.escape(_name)})(?!\*)\s*$",
            f"──────────\n*\1*",
            text,
            flags=_re.MULTILINE,
        )

    return text

def _run_batch_2(slack_uid, supabase, openai_client) -> str:
    """Batch 2: About + Skills + Experience + Featured."""
    print(f"[alex.phase_1] {slack_uid} running Batch 2 (About + Skills + Experience + Featured)")
    text = run_batch_2(supabase, slack_uid, openai_client)

    parts = _split_batch(text)
    section_keys = ["about", "skills", "experience", "featured"]
    for i, key in enumerate(section_keys):
        if i < len(parts):
            write_section_finding(supabase, slack_uid, key, parts[i])

    update_state(supabase, slack_uid, {"audit_section_index": 5})

    return text


def _run_batch_3(slack_uid, supabase, openai_client) -> str:
    """Batch 3: Banner + Photo + Activity + Closing read. Final batch."""
    print(f"[alex.phase_1] {slack_uid} running Batch 3 (Banner + Photo + Activity + Close)")
    text = run_batch_3(supabase, slack_uid, openai_client)

    parts = _split_batch(text)
    # Expected structure: [banner_topcard, photo, activity, closing_read]
    if len(parts) >= 1:
        write_section_finding(supabase, slack_uid, "banner_topcard", parts[0])
    if len(parts) >= 2:
        write_section_finding(supabase, slack_uid, "photo", parts[1])
    if len(parts) >= 3:
        write_section_finding(supabase, slack_uid, "activity", parts[2])
    if len(parts) >= 4:
        write_audit_complete(supabase, slack_uid, parts[3])

    transition_to(supabase, slack_uid, "phase_1_complete", {
        "audit_section_index": 9,
    })

    return text
