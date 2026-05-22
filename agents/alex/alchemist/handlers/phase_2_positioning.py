"""
Alex — Phase 2 Handler (Rebuild)
==================================
Three sub-steps: 3A (positioning sentence), 3B (entity stack), 3C (tone).
Stores full variant text properly so Phase 3 close never sees pick letters.
"""

import os
import sys
import re
from pathlib import Path
from typing import Optional

from openai import OpenAI
from supabase import Client

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ALCH_DIR = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _ALCH_DIR)

from phase_state import get_state, update_state, transition_to
from session_data import write_data, read_data, get_phase_0_progress

# Import prompts from the rebuilt prompts module
from prompts import (
    PHASE_2_OPENER,
    STEP_3A_SYSTEM, STEP_3A_USER,
    STEP_3B_SYSTEM, STEP_3B_USER,
    STEP_3C_SYSTEM, STEP_3C_USER,
    PHASE_2_CLOSE,
)

MODEL = "anthropic/claude-sonnet-4.6"


# ─── Lock detection (shared with Phase 3) ─────────────────────────────────────
def _normalize(msg: str) -> str:
    """Collapse repeated chars: lockked → locked."""
    return re.sub(r'(.)\1+', r'\1', msg.lower().strip())


def _is_lock(msg: str) -> bool:
    lower = msg.lower().strip()
    norm = _normalize(msg)

    # Single picks
    if lower in {"a", "b", "c", "d", "e", "1", "2", "3"}:
        return True
    # Short confirms
    if lower in {"ok", "yes", "yep", "go", "done", "good", "lock"}:
        return True
    # "locked" in either raw or normalized
    if ("locked" in lower or "locked" in norm) and len(lower) < 25:
        return True
    confirms = ["go ahead", "move on", "confirmed", "lock it",
                "looks good", "that works", "proceed", "approved",
                "next", "continue", "forward", "advance", "keep going"]
    return any(lower == c or lower.startswith(c) or norm == c or norm.startswith(c)
               for c in confirms)


# ─── Helpers ──────────────────────────────────────────────────────────────────
def _call(client: OpenAI, system: str, user: str, max_tokens: int = 2000) -> str:
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=max_tokens,
    )
    return (resp.choices[0].message.content or "").strip()


def _extract_pick(msg: str) -> Optional[str]:
    """Extract a pick letter (A, B, C, D, E) or number (1, 2, 3) from a message."""
    s = msg.strip().lower()
    if s in {"a", "b", "c", "d", "e", "1", "2", "3"}:
        return s
    # Try first character
    if len(s) > 0 and s[0] in "abcde123":
        # Only if it's clearly a pick (short message)
        if len(s) <= 10:
            return s[0]
    return None


def _resolve_variant_text(pick: str, variants_block: str) -> Optional[str]:
    """
    Given a pick (A, B, C, D, 1, 2, 3) and the variants block delivered to
    the exec, extract the full text of the chosen variant.

    Handles formats:
      - *Option D — Title*
      - Option D — Title
      - D. Title
      - D) Title
      - Variant 2 / Option 2
    """
    import re as _re

    if not variants_block or not pick:
        return None

    # Normalise pick to uppercase letter (handles "1"→"A" for numbered variants)
    _LETTER_MAP = {"1": "A", "2": "B", "3": "C", "4": "D", "5": "E"}
    ltr = pick.strip().upper()
    if ltr in _LETTER_MAP:
        ltr = _LETTER_MAP[ltr]
    if len(ltr) != 1 or ltr not in "ABCDEF":
        # Try first letter
        ltr = pick.strip().upper()[0] if pick.strip() else ""
        if ltr not in "ABCDEF":
            return None

    # Pattern: optional asterisks, "Option X" or just "X", then separator
    # Matches: *Option D —*, Option D —, D., D)
    label_pat = _re.compile(
        r"(?:^|\n)\s*\*?(?:Option\s+)?"
        + _re.escape(ltr)
        + r"(?:\s*[—\-]|[.)\*]).*?(?:\n|$)",
        _re.IGNORECASE | _re.MULTILINE,
    )

    # Find all option label positions
    label_positions = [(m.start(), m.end()) for m in label_pat.finditer(variants_block)]
    if not label_positions:
        return None

    # Find the position of our target label
    target_pos = None
    for i, (start, end) in enumerate(label_positions):
        snippet = variants_block[start:end].strip().lstrip("*").strip()
        # Check if this label matches our letter
        first_letter = ""
        # Try "Option X" pattern
        om = _re.match(r"Option\s+([A-F])", snippet, _re.IGNORECASE)
        if om:
            first_letter = om.group(1).upper()
        else:
            # Try bare letter pattern
            bm = _re.match(r"([A-F])[.)\-\s]", snippet, _re.IGNORECASE)
            if bm:
                first_letter = bm.group(1).upper()

        if first_letter == ltr:
            # Content runs from end of this label to start of next label (or end)
            content_start = end
            content_end = label_positions[i + 1][0] if i + 1 < len(label_positions) else len(variants_block)
            content = variants_block[content_start:content_end].strip()
            # Strip leading dividers
            content = _re.sub(r"^[─\-]{3,}\s*", "", content).strip()
            # Strip trailing dividers
            content = _re.sub(r"\s*[─\-]{3,}\s*$", "", content).strip()
            # Strip blockquote markers from multi-line option text
            content_lines = [ln.lstrip("> ").rstrip() for ln in content.split("\n")]
            content = "\n".join(content_lines).strip()
            if content:
                return content

    return None



def _build_phase2_context(supabase: Client, slack_uid: str) -> str:
    """Load full HIP + Phase 1 audit + PDF for Phase 2 prompts."""
    progress = get_phase_0_progress(supabase, slack_uid)

    dim_names = {1: "Origin Story", 2: "Unfair Advantage", 3: "Belief System",
                 4: "Audience", 5: "Transformation"}
    hip_lines = []
    for idx in range(1, 6):
        dim = progress["dimensions"].get(idx, {})
        answer = str(dim.get("q1_answer") or "")
        synth = str(dim.get("synthesis") or "")
        hip_lines.append(f"  Dim {idx} ({dim_names[idx]}):")
        if answer:
            hip_lines.append(f"    Answer: {answer}")
        if synth:
            hip_lines.append(f"    Synthesis: {synth}")
    hip_block = "\n".join(hip_lines)

    audit_sections = ["headline", "about", "skills", "experience",
                      "featured", "banner_topcard", "photo", "activity"]
    audit_lines = []
    for sec in audit_sections:
        finding = read_data(supabase, slack_uid, f"phase_1_section_{sec}")
        if finding:
            audit_lines.append(f"  [{sec.upper()}]: {str(finding)[:500]}")
    audit_block = "\n".join(audit_lines) if audit_lines else "(no audit findings)"

    pdf_text = str(progress.get("linkedin_pdf_text") or "")[:5000]

    return f"""HUMAN IDENTITY PROFILE (full):
{hip_block}

PHASE 1 360BREW AUDIT (all sections):
{audit_block}

LINKEDIN PDF (source of truth for named entities, employers, real details):
{pdf_text}"""


# ─── Main dispatcher ─────────────────────────────────────────────────────────
def handle_phase_2_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    state = get_state(supabase, slack_uid)
    if not state:
        return "Lost the session. Tell Imran."

    current_phase = state.get("current_phase")
    sub_step = state.get("phase_2_sub_step") or "not_started"

    # Entry: phase_1_complete and not started
    if current_phase == "phase_1_complete" and sub_step == "not_started":
        return _deliver_step_3a(slack_uid, supabase, client)

    # Step 3A delivered, waiting for pick
    if sub_step == "3a_delivered":
        return _handle_step_3a_response(slack_uid, inbound_message, supabase, client)

    # Step 3B delivered, waiting for confirmation
    if sub_step == "3b_delivered":
        return _handle_step_3b_response(slack_uid, inbound_message, supabase, client)

    # Step 3C delivered, waiting for pick
    if sub_step == "3c_delivered":
        return _handle_step_3c_response(slack_uid, inbound_message, supabase, client)

    # Phase 2 complete
    if current_phase == "phase_2_complete":
        return ("Phase 2 is already locked. Phase 3 is underway.")

    return "I lost track of the Phase 2 state. Check the session state."


# ─── Step 3A: Positioning Sentence ───────────────────────────────────────────
def _deliver_step_3a(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    context = _build_phase2_context(supabase, slack_uid)
    user = STEP_3A_USER.format(full_context=context)
    output = _call(client, STEP_3A_SYSTEM, user, max_tokens=2000)

    # Store the full variants block for later resolution
    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3a_variants",
               output, confirmed=False)
    update_state(supabase, slack_uid, {"phase_2_sub_step": "3a_delivered"})

    return PHASE_2_OPENER + "\n\n" + output


def _handle_step_3a_response(slack_uid: str, msg: str,
                              supabase: Client, client: OpenAI) -> str:
    pick = _extract_pick(msg)

    if pick and _is_lock(msg):
        # Lock: resolve the full variant text and store it
        variants = str(read_data(supabase, slack_uid, "phase_2_step_3a_variants") or "")
        full_text = _resolve_variant_text(pick, variants)

        if not full_text:
            # Robust fallback: search variants block directly for this option's content
            _vraw = str(read_data(supabase, slack_uid, "phase_2_step_3a_variants") or "")
            _ltr  = pick.upper()
            # Strategy 1: Option X label on its own line, grab content until next Option
            _pat1 = re.compile(
                r"(?:^|\n)[ \t]*(?:Option[ \t]+" + re.escape(_ltr) + r"[^\n]*\n"
                r"|" + re.escape(_ltr) + r"[.)][^\n]*\n)"
                r"([\s\S]+?)(?=\n[ \t]*(?:Option[ \t]+[A-F]|[A-F][.)])|\Z)",
                re.IGNORECASE,
            )
            _m1 = _pat1.search(_vraw)
            if _m1:
                full_text = _m1.group(1).strip()
            if not full_text:
                # Strategy 2: paragraph that starts with the letter label
                for _para in _vraw.split("\n\n"):
                    _first = _para.strip().splitlines()[0] if _para.strip() else ""
                    if re.match(r"^\s*(?:Option\s+" + re.escape(_ltr) + r"|"
                                + re.escape(_ltr) + r"[.)])", _first, re.IGNORECASE):
                        _body_lines = _para.strip().splitlines()[1:]
                        full_text = "\n".join(_body_lines).strip()
                        if full_text:
                            break
            if not full_text:
                # Last resort — keep old placeholder so downstream code still works
                full_text = f"(pick {pick.upper()} — see variants for full text)"

        # Store as the canonical positioning sentence
        write_data(supabase, slack_uid, "phase_2", "phase_2_positioning_sentence",
                   full_text, confirmed=True)

        ack = f"Locked. Option {pick.upper()} is the positioning sentence.\n\n"
        return ack + _deliver_step_3b(slack_uid, supabase, client)

    # Not a clear pick — treat as adjustment, regenerate variants
    context = _build_phase2_context(supabase, slack_uid)
    feedback = f"\n\nEXEC FEEDBACK ON PREVIOUS VARIANTS: {msg}\n\nIncorporate this and regenerate."
    user = STEP_3A_USER.format(full_context=context) + feedback
    output = _call(client, STEP_3A_SYSTEM, user, max_tokens=2000)

    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3a_variants",
               output, confirmed=False)

    return "Adjusted positioning options:\n\n" + output


# ─── Step 3B: Named Entity Stack ─────────────────────────────────────────────
def _deliver_step_3b(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    context = _build_phase2_context(supabase, slack_uid)
    pos = str(read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "")

    user = STEP_3B_USER.format(full_context=context, positioning_sentence=pos)
    output = _call(client, STEP_3B_SYSTEM, user, max_tokens=1500)

    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3b_output",
               output, confirmed=False)
    update_state(supabase, slack_uid, {"phase_2_sub_step": "3b_delivered"})

    return output


def _handle_step_3b_response(slack_uid: str, msg: str,
                              supabase: Client, client: OpenAI) -> str:
    if _is_lock(msg):
        # Lock the entity stack
        stack_output = str(read_data(supabase, slack_uid, "phase_2_step_3b_output") or "")
        write_data(supabase, slack_uid, "phase_2", "phase_2_entity_stack",
                   stack_output, confirmed=True)

        return ("Locked. The Primary and Secondary stacks are set.\n\n" +
                _deliver_step_3c(slack_uid, supabase, client))

    # Adjustment
    context = _build_phase2_context(supabase, slack_uid)
    pos = str(read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "")
    feedback = f"\n\nEXEC FEEDBACK: {msg}\n\nIncorporate and regenerate."
    user = STEP_3B_USER.format(full_context=context, positioning_sentence=pos) + feedback
    output = _call(client, STEP_3B_SYSTEM, user, max_tokens=1500)

    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3b_output",
               output, confirmed=False)

    return "Adjusted entity stack:\n\n" + output


# ─── Step 3C: Tone Decision ──────────────────────────────────────────────────
def _deliver_step_3c(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    context = _build_phase2_context(supabase, slack_uid)
    user = STEP_3C_USER.format(full_context=context)
    output = _call(client, STEP_3C_SYSTEM, user, max_tokens=1200)

    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3c_output",
               output, confirmed=False)
    update_state(supabase, slack_uid, {"phase_2_sub_step": "3c_delivered"})

    return output


def _handle_step_3c_response(slack_uid: str, msg: str,
                              supabase: Client, client: OpenAI) -> str:
    lower = msg.lower().strip()

    # Detect tone selection — handles "1", "2", "3", "1 and 2", "architect", etc.
    tone = None
    has_1 = "1" in lower or "architect" in lower
    has_2 = "2" in lower or "operator" in lower
    has_3 = "3" in lower or "curator" in lower

    if has_1 and has_2 and not has_3:
        tone = "Architect-Operator hybrid"
    elif has_1 and has_3 and not has_2:
        tone = "Architect-Curator hybrid"
    elif has_2 and has_3 and not has_1:
        tone = "Operator-Curator hybrid"
    elif has_1:
        tone = "The Architect"
    elif has_2:
        tone = "The Operator"
    elif has_3:
        tone = "The Curator"

    # Lock conditions: explicit lock keyword OR clear tone selection
    if tone and (_is_lock(msg) or has_1 or has_2 or has_3):
        write_data(supabase, slack_uid, "phase_2", "phase_2_tone_decision",
                   tone, confirmed=True)
        return _close_phase_2(slack_uid, supabase, client)

    # Adjustment
    context = _build_phase2_context(supabase, slack_uid)
    feedback = f"\n\nEXEC FEEDBACK: {msg}\n\nIncorporate and regenerate."
    user = STEP_3C_USER.format(full_context=context) + feedback
    output = _call(client, STEP_3C_SYSTEM, user, max_tokens=1200)

    return "Adjusted tone options:\n\n" + output


def _close_phase_2(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    pos = str(read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "")
    stack = str(read_data(supabase, slack_uid, "phase_2_entity_stack") or "")
    tone = str(read_data(supabase, slack_uid, "phase_2_tone_decision") or "")

    # Extract just the Primary stack list for the close
    primary_match = re.search(r"Primary Stack[^:]*:\s*\n(.*?)(?:\n\s*Secondary|\Z)",
                               stack, re.DOTALL | re.IGNORECASE)
    primary = primary_match.group(1).strip() if primary_match else stack[:300]

    transition_to(supabase, slack_uid, "phase_2_complete",
                  {"phase_2_sub_step": "complete"})

    phase_2_close = PHASE_2_CLOSE.format(
        positioning_sentence=pos[:300],
        primary_stack=primary[:300],
        tone=tone,
    )

    # Auto-start Phase 3 — no user tap needed
    try:
        from handlers.phase_3_rewrites import handle_phase_3_turn as _ph3
        phase_3_open = _ph3(slack_uid, "", supabase, client)
        if phase_3_open:
            return [phase_2_close, phase_3_open]
    except Exception as _e:
        print(f"[alex.phase_2] auto-start Phase 3 failed: {_e}")

    return phase_2_close
