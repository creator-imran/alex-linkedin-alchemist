"""
Alex — Phase 3 Handler (Rebuild)
==================================
5 steps: Headline, About, Skills, Experience (interview), Featured.
Full cumulative context per step. Inverted lock logic (default = adjust).
Specific editorial acknowledgment after every pick.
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

from prompts import (
    STEP_4_HEADLINE,
    STEP_5_ABOUT,
    STEP_6_SKILLS,
    STEP_7_EXPERIENCE_INTERVIEW,
    STEP_7_EXPERIENCE_BULLETS,
    STEP_8_FEATURED,
    PHASE_3_CLOSE,
)

MODEL = "anthropic/claude-sonnet-4.6"


# ─── Step sequence (5 steps only — banner+photo moved to Phase 5) ────────────
STEP_NAMES = {
    4: "Headline",
    5: "About",
    6: "Skills",
    7: "Experience",
    8: "Featured",
}

# User-facing step numbers (internal steps 4-8 → display 1-5)
STEP_DISPLAY_NUM = {4: 1, 5: 2, 6: 3, 7: 4, 8: 5}

STEP_DATA_KEYS = {
    4: "phase_3_headline",
    5: "phase_3_about",
    6: "phase_3_skills",
    7: "phase_3_experience",
    8: "phase_3_featured",
}

STEP_PROMPTS = {
    4: STEP_4_HEADLINE,
    5: STEP_5_ABOUT,
    6: STEP_6_SKILLS,
    8: STEP_8_FEATURED,
}


# ─── Lock detection (inverted: default = adjust, only clear locks lock) ──────
def _normalize(msg: str) -> str:
    return re.sub(r'(.)\1+', r'\1', msg.lower().strip())


def _is_lock(msg: str) -> bool:
    """Only True for unambiguous confirmations. Everything else = feedback."""
    lower = msg.lower().strip()
    norm = _normalize(msg)

    if lower in {"1", "2", "3", "a", "b", "c"}:
        return True
    if lower in {"ok", "yes", "yep", "go", "done", "good", "lock"}:
        return True
    if ("locked" in lower or "locked" in norm) and len(lower) < 25:
        return True

    confirms = ["go ahead", "move on", "confirmed", "lock it",
                "looks good", "that works", "proceed", "approved",
                "next", "continue", "forward", "advance", "keep going",
                "all good", "perfect", "ship it"]
    return any(lower == c or lower.startswith(c) or norm == c or norm.startswith(c)
               for c in confirms)


def _extract_pick(msg: str) -> Optional[str]:
    s = msg.strip().lower()
    if s in {"1", "2", "3"}:
        return s
    if len(s) > 0 and s[0] in "123" and len(s) <= 5:
        return s[0]
    return None


# ─── LLM call ─────────────────────────────────────────────────────────────────
def _call(client: OpenAI, system: str, user: str, max_tokens: int = 2500) -> str:
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=max_tokens,
    )
    return (resp.choices[0].message.content or "").strip()


# ─── Positioning sentence resolver ────────────────────────────────────────────
def _resolve_positioning_sentence(supabase: Client, slack_uid: str) -> str:
    """Robust positioning sentence resolution. Never returns meta-commentary."""
    META_PHRASES = [
        "strong bones", "internal note", "restructuring", "not locked",
        "what i am keeping", "your current about", "here is what",
        "rewrite", "ready to paste",
    ]

    def is_meta(text: str) -> bool:
        if not text or len(text.strip()) < 25:
            return True
        t = text.lower()
        return any(p in t for p in META_PHRASES)

    # Strategy 1: Direct read
    pos_raw = str(read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "")
    if not is_meta(pos_raw) and not pos_raw.strip().lower() in {"a", "b", "c", "d", "1", "2", "3"}:
        return pos_raw[:300]

    # Strategy 2: Resolve from variants
    variants = str(read_data(supabase, slack_uid, "phase_2_step_3a_variants") or "")
    if variants and pos_raw:
        pick = pos_raw.strip().lower()
        if pick in {"a", "b", "c", "d"}:
            label = f"option {pick}"
            in_v = False
            collected = []
            for line in variants.split("\n"):
                stripped = line.strip()
                if stripped.lower().startswith(label):
                    in_v = True
                    continue
                if in_v:
                    if stripped.lower().startswith("option ") or stripped.lower().startswith("which"):
                        break
                    if stripped:
                        collected.append(stripped)
            text = " ".join(collected).strip()
            if len(text) > 30 and not is_meta(text):
                return text[:300]

    # Strategy 3: Use Headline
    headline = str(read_data(supabase, slack_uid, "phase_3_headline") or "")
    if len(headline) > 25 and not is_meta(headline):
        return headline[:300]

    # Fallback
    return "AI-powered RevOps and marketing infrastructure built before you need it"


# ─── Full cumulative context ─────────────────────────────────────────────────
def _build_context(supabase: Client, slack_uid: str, current_step: int) -> str:
    """Build full cumulative context — matches Perplexity Space approach."""
    progress = get_phase_0_progress(supabase, slack_uid)

    pos = _resolve_positioning_sentence(supabase, slack_uid)
    stack = str(read_data(supabase, slack_uid, "phase_2_entity_stack") or "(not locked)")
    tone = str(read_data(supabase, slack_uid, "phase_2_tone_decision") or "(not locked)")

    # Full HIP — all 5 dimensions, untruncated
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

    # All Phase 1 audit findings
    audit_sections = ["headline", "about", "skills", "experience",
                      "featured", "banner_topcard", "photo", "activity"]
    audit_lines = []
    for sec in audit_sections:
        finding = read_data(supabase, slack_uid, f"phase_1_section_{sec}")
        if finding:
            audit_lines.append(f"  [{sec.upper()}]: {str(finding)[:500]}")
    audit_block = "\n".join(audit_lines) if audit_lines else "(no audit findings)"

    # Previously locked Phase 3 sections (only those before current step)
    locked_sections = []
    bad_values = {"locked", "1", "2", "3", "a", "b", "c", "next", "continue", "go"}
    for step_n in [4, 5, 6, 7, 8]:
        if step_n >= current_step:
            break
        key = STEP_DATA_KEYS[step_n]
        val = read_data(supabase, slack_uid, key)
        if val and len(str(val)) > 15 and str(val).lower().strip() not in bad_values:
            locked_sections.append(f"  [LOCKED {STEP_NAMES[step_n].upper()}]:\n{str(val)[:1000]}")
    locked_block = "\n\n".join(locked_sections) if locked_sections else "(no previous sections locked yet)"

    pdf_text = str(progress.get("linkedin_pdf_text") or "")[:6000]

    return f"""POSITIONING SENTENCE: {pos}

NAMED ENTITY STACK: {stack}

TONE DECISION: {tone}

HUMAN IDENTITY PROFILE (full):
{hip_block}

PHASE 1 360BREW AUDIT (all sections):
{audit_block}

PREVIOUSLY LOCKED PHASE 3 SECTIONS (for coherence — match the established voice):
{locked_block}

LINKEDIN PDF (source of truth for named entities, employers, real details):
{pdf_text}"""


# ─── About section preamble stripper ──────────────────────────────────────────
def _strip_about_preamble(text: str) -> str:
    """Remove Step 5 meta-commentary, keep only the actual About copy."""
    sep = "──────────"
    if sep in text:
        parts = text.split(sep)
        # First substantive part that doesn't start with meta phrases
        for part in parts[1:]:  # skip first part (preamble)
            stripped = part.strip()
            if not stripped:
                continue
            if not stripped.lower().startswith(("character count", "if this is wrong")):
                # Strip character count line if present at the end
                lines = [l for l in stripped.split("\n")
                         if not l.strip().lower().startswith("character count")]
                return "\n".join(lines).strip()
    return text


# ─── Pick acknowledgment generator ───────────────────────────────────────────
def _generate_acknowledgment(step: int, pick_text: str, context: str,
                              client: OpenAI) -> str:
    """One sentence of specific editorial observation about the exec's pick."""
    step_name = STEP_NAMES.get(step, "this section")

    system = """You are a senior LinkedIn positioning expert. The exec just picked
a variant. Write exactly ONE sentence acknowledging the choice.

The sentence must name a SPECIFIC mechanism — why this choice works, what effect
it has on the reader or 360Brew classification. NOT generic praise.

Good examples:
  "Locked. Variant 3 carries the contrast from your positioning into the headline."
  "Good pick. The first clause does the topical anchor work before any pipe."

Bad examples (never write these):
  "Great choice!" "Excellent!" "Perfect!"

One sentence. Specific. No filler. ZERO em dashes."""

    user = f"Step: {step_name}\nWhat they picked: {pick_text[:300]}\nContext:\n{context[:1000]}"

    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=80,
        )
        ack = (resp.choices[0].message.content or "").strip()
        # Reject hollow output
        hollow = ["great", "excellent", "wonderful", "amazing", "fantastic",
                  "perfect choice", "good choice"]
        if any(w in ack.lower() for w in hollow) and len(ack) < 60:
            return ""
        return ack
    except Exception:
        return ""


# ─── Main dispatcher ─────────────────────────────────────────────────────────
def handle_phase_3_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    state = get_state(supabase, slack_uid)
    if not state:
        return "Lost the session. contact support."

    step = int(state.get("rewrite_step") or 0)
    status = state.get("rewrite_step_status") or "not_started"

    # Entry: Phase 2 complete, Phase 3 not started
    if step == 0:
        return _deliver_step(4, slack_uid, supabase, client)

    # Step 7 interview waiting for highlights
    if step == 7 and status == "interview":
        return _handle_step_7_highlights(slack_uid, inbound_message, supabase, client)

    # Step delivered, waiting for lock or feedback
    if status == "delivered":
        if _is_lock(inbound_message):
            return _lock_and_advance(step, inbound_message, slack_uid, supabase, client)
        # Not a clear lock — treat as feedback, redeliver with adjustment
        return _redeliver_step(step, inbound_message, slack_uid, supabase, client)

    # Status = locked, advancing to next step
    if status == "locked":
        next_step = step + 1
        if next_step > 8:
            return _close_phase_3(slack_uid, supabase, client)
        return _deliver_step(next_step, slack_uid, supabase, client)

    # Phase 3 complete
    if step >= 9:
        return ("Phase 4 scoring is starting now."
                "360Brew scoring pass.")

    return "Lost track of step state. contact support."


# ─── Deliver a step ──────────────────────────────────────────────────────────
def _deliver_step(step: int, slack_uid: str, supabase: Client,
                  client: OpenAI) -> str:
    # Step 7 is special: interview first
    if step == 7:
        return _deliver_step_7_interview(slack_uid, supabase, client)

    context = _build_context(supabase, slack_uid, step)
    system = STEP_PROMPTS[step]
    user = f"Full context for the rewrite:\n\n{context}\n\nGenerate now per the format spec."

    output = _call(client, system, user, max_tokens=2500 if step != 5 else 3000)

    update_state(supabase, slack_uid, {
        "rewrite_step": step,
        "rewrite_step_status": "delivered",
    })

    note = "\n\n_All outputs are saved to your Session Report. No need to copy now._"
    return output + note


def _redeliver_step(step: int, feedback: str, slack_uid: str,
                     supabase: Client, client: OpenAI) -> str:
    """Re-deliver a step incorporating exec feedback."""
    if step == 7:
        # Step 7 redelivery means they want different bullets — re-call with feedback
        highlights = str(read_data(supabase, slack_uid, "phase_3_experience_highlights") or "")
        if highlights:
            context = _build_context(supabase, slack_uid, 7)
            user = STEP_7_EXPERIENCE_BULLETS.format(
                highlights=highlights + f"\n\nEXEC FEEDBACK ON BULLETS: {feedback}",
                full_context=context,
            )
            output = _call(client, STEP_7_EXPERIENCE_BULLETS, user, max_tokens=4000)
            return "Adjusted Experience:\n\n" + output

    context = _build_context(supabase, slack_uid, step)
    system = STEP_PROMPTS.get(step, STEP_4_HEADLINE)
    user = (f"Full context for the rewrite:\n\n{context}\n\n"
            f"EXEC FEEDBACK ON PREVIOUS DELIVERY: {feedback}\n\n"
            f"Incorporate this feedback and regenerate per the format spec.")

    output = _call(client, system, user, max_tokens=2500 if step != 5 else 3000)
    return f"Adjusted {STEP_NAMES[step]}:\n\n" + output


# ─── Step 7 interview flow ───────────────────────────────────────────────────
def _deliver_step_7_interview(slack_uid: str, supabase: Client,
                                client: OpenAI) -> str:
    progress = get_phase_0_progress(supabase, slack_uid)
    pdf_text = str(progress.get("linkedin_pdf_text") or "")

    # Build the interview message — read all companies from PDF
    context = _build_context(supabase, slack_uid, 7)
    user = (f"LinkedIn PDF (extract every company with dates):\n\n{pdf_text[:6000]}\n\n"
            f"Generate the interview message per the format spec. Include EVERY company.")

    output = _call(client, STEP_7_EXPERIENCE_INTERVIEW, user, max_tokens=1500)

    update_state(supabase, slack_uid, {
        "rewrite_step": 7,
        "rewrite_step_status": "interview",
    })

    return output


def _handle_step_7_highlights(slack_uid: str, highlights: str,
                                supabase: Client, client: OpenAI) -> str:
    # Guard: reject shortcut answers that skip the interview
    _SHORTCUTS = [
        "assume", "as per my profile", "use my profile", "from my profile",
        "check my profile", "see my profile", "same as profile",
        "from the pdf", "use the pdf", "skip", "pass", "n/a",
    ]
    if any(s in highlights.strip().lower() for s in _SHORTCUTS) and len(highlights.strip()) < 80:
        return (
            "The interview cannot be skipped.\n\n"
            "Generic bullets built from profile assumptions describe a category, "
            "not a person. Give me one real thing per company — a number, a tool "
            "deployed, a problem solved, a system built. Even one sentence per "
            "role is enough.\n\n"
            "Format your reply like this:\n"
            "*Inspirit Vision:* built n8n workflow that replaced manual lead routing\n"
            "*Augnito:* ranked 14 clinical keywords in 90 days via content architecture"
        )

    # Store highlights
    write_data(supabase, slack_uid, "phase_3_step_7",
               "phase_3_experience_highlights", highlights, confirmed=False)

    # Generate bullets from highlights
    context = _build_context(supabase, slack_uid, 7)
    system_user = STEP_7_EXPERIENCE_BULLETS.format(
        highlights=highlights, full_context=context,
    )

    output = _call(client, STEP_7_EXPERIENCE_BULLETS, system_user, max_tokens=4000)

    # Store the bullets immediately as the experience content
    write_data(supabase, slack_uid, "phase_3_step_7", "phase_3_experience",
               output, confirmed=False)

    update_state(supabase, slack_uid, {
        "rewrite_step": 7,
        "rewrite_step_status": "delivered",
    })

    return output


# ─── Lock and advance ────────────────────────────────────────────────────────
def _lock_and_advance(step: int, msg: str, slack_uid: str,
                      supabase: Client, client: OpenAI) -> str:
    pick = _extract_pick(msg)
    pick_text = pick or msg

    # For multi-variant steps, resolve full variant text from output
    data_key = STEP_DATA_KEYS[step]

    if step == 7:
        # Experience: bullets already stored during interview response
        existing = read_data(supabase, slack_uid, data_key)
        if existing and len(str(existing)) > 50:
            write_data(supabase, slack_uid, f"phase_3_step_{step}",
                       data_key, existing, confirmed=True)
        else:
            # Shouldn't happen, but fallback
            write_data(supabase, slack_uid, f"phase_3_step_{step}",
                       data_key, pick_text, confirmed=True)
    elif step == 5:
        # About: strip preamble before storing
        about_output = str(read_data(supabase, slack_uid,
                                       f"phase_3_step_5_raw_output") or "")
        clean_about = _strip_about_preamble(about_output) if about_output else pick_text
        write_data(supabase, slack_uid, f"phase_3_step_{step}",
                   data_key, clean_about, confirmed=True)
    else:
        # Headline, Skills, Featured: store the locked output
        # We need to retrieve the actual delivered output and store the chosen variant
        delivered = str(read_data(supabase, slack_uid,
                                    f"phase_3_step_{step}_raw_output") or pick_text)
        write_data(supabase, slack_uid, f"phase_3_step_{step}",
                   data_key, delivered, confirmed=True)

    # Generate acknowledgment
    context = _build_context(supabase, slack_uid, step)
    ack = _generate_acknowledgment(step, pick_text, context, client)

    # Advance to next step
    next_step = step + 1
    if next_step > 8:
        update_state(supabase, slack_uid, {"rewrite_step_status": "locked"})
        close = _close_phase_3(slack_uid, supabase, client)
        return (ack + "\n\n" + close) if ack else close

    update_state(supabase, slack_uid, {"rewrite_step_status": "locked"})
    next_content = _deliver_step(next_step, slack_uid, supabase, client)
    return (ack + "\n\n" + next_content) if ack else next_content


# ─── Phase 3 close ───────────────────────────────────────────────────────────
def _close_phase_3(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    pos = _resolve_positioning_sentence(supabase, slack_uid)

    transition_to(supabase, slack_uid, "phase_3_complete",
                  {"rewrite_step": 9, "rewrite_step_status": "complete"})

    # Auto-start Phase 4 — no user tap needed
    _close_msg = PHASE_3_CLOSE.format(positioning_sentence=pos[:300])
    try:
        from handlers.phase_4_iteration import handle_phase_4_turn as _ph4
        _ph4_open = _ph4(slack_uid, "", supabase, client)
        if _ph4_open and isinstance(_ph4_open, str) and len(_ph4_open) > 20:
            return [_close_msg, _ph4_open]
    except Exception as _e:
        print(f"[alex.phase_3] auto-start Phase 4 failed: {_e}")
    return _close_msg
