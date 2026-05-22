"""
Alex — Phase 4 Handler (Rebuild)
==================================
Single message. 360Brew scoring + action items only. No new rewrites.
"""

import os
import sys
from pathlib import Path

from openai import OpenAI
from supabase import Client

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ALCH_DIR = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _ALCH_DIR)

from phase_state import get_state, update_state, transition_to
from session_data import write_data, read_data, get_phase_0_progress

from prompts import PHASE_4_SCORING, PHASE_4_USER

MODEL = "anthropic/claude-sonnet-4.6"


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


def _load_all_phase3_sections(supabase: Client, slack_uid: str) -> str:
    """Pull all locked Phase 3 sections into one block."""
    sections = [
        ("Headline", "phase_3_headline"),
        ("About", "phase_3_about"),
        ("Skills", "phase_3_skills"),
        ("Experience", "phase_3_experience"),
        ("Featured", "phase_3_featured"),
    ]
    bad_values = {"locked", "1", "2", "3", "a", "b", "c", "next", "go"}
    lines = []
    for name, key in sections:
        val = read_data(supabase, slack_uid, key)
        if val and str(val).lower().strip() not in bad_values:
            lines.append(f"=== {name.upper()} ===\n{str(val)[:2000]}\n")
    return "\n".join(lines) if lines else "(no sections found)"


def _load_full_context(supabase: Client, slack_uid: str) -> str:
    """Load full HIP + audit + positioning for Phase 4 scoring context."""
    progress = get_phase_0_progress(supabase, slack_uid)

    pos = str(read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "")
    stack = str(read_data(supabase, slack_uid, "phase_2_entity_stack") or "")
    tone = str(read_data(supabase, slack_uid, "phase_2_tone_decision") or "")

    dim_names = {1: "Origin", 2: "Advantage", 3: "Belief",
                 4: "Audience", 5: "Transformation"}
    hip_lines = []
    for idx in range(1, 6):
        dim = progress["dimensions"].get(idx, {})
        synth = str(dim.get("synthesis") or "")[:300]
        hip_lines.append(f"  Dim {idx} ({dim_names[idx]}): {synth}")
    hip_block = "\n".join(hip_lines)

    audit_sections = ["headline", "about", "skills", "experience",
                      "featured", "banner_topcard", "photo", "activity"]
    audit_lines = []
    for sec in audit_sections:
        finding = read_data(supabase, slack_uid, f"phase_1_section_{sec}")
        if finding:
            audit_lines.append(f"  [{sec.upper()}]: {str(finding)[:300]}")
    audit_block = "\n".join(audit_lines)

    return f"""POSITIONING: {pos[:300]}
PRIMARY STACK: {stack[:300]}
TONE: {tone}

HIP:
{hip_block}

PHASE 1 AUDIT:
{audit_block}"""


def handle_phase_4_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    state = get_state(supabase, slack_uid)
    if not state:
        return "Lost the session. Tell Imran."

    current_phase = state.get("current_phase")

    # Already complete
    if current_phase == "phase_4_complete":
        return ("Phase 4 is complete.\n\n"
                "Type *ready* to receive your deliverables now."
                "your Session Report — all profile copy, banner brief, photo "
                "guidance, and 90-day content plan as a single downloadable.")

    # Run the scoring pass
    return _run_scoring(slack_uid, supabase, client)



def _load_baseline_scores(supabase: Client, slack_uid: str) -> dict:
    """Load Phase 1 baseline scores stored by _run_baseline_scoring."""
    import json as _json
    raw = read_data(supabase, slack_uid, "phase_1_baseline_scores")
    if not raw:
        return {}
    try:
        return _json.loads(str(raw))
    except Exception:
        return {}


def _extract_new_scores(client: OpenAI, scoring_output: str) -> dict:
    """
    Quick structured extraction of scores from Phase 4 scoring output.
    Single small LLM call — asks for JSON only, 100 tokens max.
    """
    import json as _json
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[{
                "role": "user",
                "content": (
                    "Extract only the numerical scores from this 360Brew scoring output. "
                    "Respond with ONLY a JSON object, no other text. "
                    "Keys must be exactly: headline, about, skills, experience, featured. "
                    "Values must be integers 1-10.\n\n"
                    f"{scoring_output[:2000]}"
                ),
            }],
            max_tokens=80,
        )
        raw = (resp.choices[0].message.content or "").strip()
        # Strip any markdown fences
        raw = raw.strip("` \n").replace("json", "", 1).strip()
        return _json.loads(raw)
    except Exception as _e:
        print(f"[alex.phase_4] score extraction failed: {_e}")
        return {}


def _build_delta_block(baseline: dict, new_scores: dict) -> str:
    """
    Build a before/after comparison block.
    Format: Headline: 7/10 → 9/10 (+2) ✅
    """
    sections = ["headline", "about", "skills", "experience", "featured"]
    lines = ["*360Brew Score: Before Rewrites → After Rewrites*\n"]
    total_old, total_new = 0, 0
    for sec in sections:
        old = baseline.get(sec, 0)
        new = new_scores.get(sec, old)  # fall back to old if not found
        delta = new - old
        total_old += old
        total_new += new
        if delta > 0:
            trend = f"+{delta} ✅"
        elif delta < 0:
            trend = f"{delta} ⚠️"
        else:
            trend = "±0"
        lines.append(f"> *{sec.title()}:* {old}/10 → {new}/10  ({trend})")
    # Overall
    if total_old > 0:
        overall_delta = total_new - total_old
        overall_str = f"+{overall_delta}" if overall_delta >= 0 else str(overall_delta)
        lines.append(
            f"\n> *Overall:* {total_old}/50 → {total_new}/50  ({overall_str} points)"
        )
    return "\n".join(lines) + "\n\n──────────\n"

def _run_scoring(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    """Single-message scoring + action items. Includes before/after delta."""
    all_sections = _load_all_phase3_sections(supabase, slack_uid)
    full_context = _load_full_context(supabase, slack_uid)

    user = PHASE_4_USER.format(
        all_sections=all_sections[:6000],
        full_context=full_context[:3000],
    )

    # Score the Phase 3 (new) content
    output = _call(client, PHASE_4_SCORING, user, max_tokens=2000)

    # Load Phase 1 baseline scores and build delta comparison
    baseline = _load_baseline_scores(supabase, slack_uid)
    delta_prefix = ""
    if baseline:
        new_scores = _extract_new_scores(client, output)
        if new_scores:
            delta_prefix = _build_delta_block(baseline, new_scores)
        else:
            # Fallback: show baseline without delta
            delta_prefix = (
                "*360Brew Score: Baseline (pre-rewrite)*\n"
                + "\n".join(
                    f"> *{k.title()}:* {v}/10"
                    for k, v in baseline.items()
                )
                + "\n\n──────────\n"
            )

    final_output = (delta_prefix + output) if delta_prefix else output

    write_data(supabase, slack_uid, "phase_4", "phase_4_scoring_output",
               final_output, confirmed=True)

    transition_to(supabase, slack_uid, "phase_4_complete",
                  {"iteration_round": 1})

    return final_output
