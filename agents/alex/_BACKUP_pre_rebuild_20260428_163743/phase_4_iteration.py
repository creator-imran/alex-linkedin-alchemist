import re
"""
Alex — Phase 4: Review + Iteration
=====================================
Two persona simulations, then a final score and iteration offer.

Round 1: Founder Persona reads the full rewritten profile end-to-end.
  Scores each section 1-10. Names what lands, what still has friction.
  Produces a prioritized list of iteration items.

Round 2: Operator/CMO Persona reads the same profile.
  Same scoring, different lens. Operator cares about proof, specificity,
  systems evidence. Founder cares about "would I hire this person."

After both simulations: Alex summarizes combined findings, flags anything
below 8/10, and offers one targeted iteration per flagged section.

Model: Claude Sonnet 4.6 — Phase 4 onwards uses Sonnet for quality.
"""

import os
import sys
from pathlib import Path
from typing import Optional

from openai import OpenAI
from supabase import Client

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ALCH_DIR = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _ALCH_DIR)

from phase_state import get_state, update_state, transition_to
from session_data import write_data, read_data, get_phase_0_progress
from question_validator import scan_output


MODEL = "anthropic/claude-sonnet-4.6"


def _call(client: OpenAI, system: str, user: str, max_tokens: int = 3000) -> str:
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=max_tokens,
    )
    return scan_output(
        (resp.choices[0].message.content or "").strip(),
        must_have_options=False
    )["auto_fixed_text"]


def _load_all_rewrites(supabase: Client, slack_uid: str) -> str:
    """Pull all locked Phase 3 copy into one block for persona to read."""
    keys = {
        "Headline": "phase_3_headline",
        "About": "phase_3_about",
        "Skills": "phase_3_skills",
        "Experience": "phase_3_experience",
        "Featured": "phase_3_featured",
        "Banner": "phase_3_banner",
        "Photo": "phase_3_photo",
    }
    lines = ["FULL REWRITTEN PROFILE:\n"]
    for label, key in keys.items():
        val = read_data(supabase, slack_uid, key)
        if val:
            lines.append(f"--- {label} ---")
            lines.append(str(val)[:1000])
            lines.append("")
    return "\n".join(lines)


def _load_hip(supabase: Client, slack_uid: str) -> str:
    progress = get_phase_0_progress(supabase, slack_uid)
    pos = read_data(supabase, slack_uid, "phase_2_positioning_sentence") or ""
    name = progress.get("exec_full_name") or "the executive"
    dims = []
    dim_names = {1: "Origin", 2: "Advantage", 3: "Beliefs", 4: "Audience", 5: "Transformation"}
    for i in range(1, 6):
        d = progress["dimensions"].get(i, {})
        synth = str(d.get("synthesis") or "")[:200]
        dims.append(f"  {dim_names[i]}: {synth}")
    return f"Executive: {name}\nPositioning: {pos}\n\nHIP:\n" + "\n".join(dims)


# ─── Persona prompts ──────────────────────────────────────────────────────────
BREW_SCORING_PROMPT = """You are a LinkedIn algorithm expert who knows 360Brew deeply.
Score this profile against 360Brew's actual ranking criteria.

360BREW SCORING CRITERIA:
- Headline: Is the topical anchor specific? Does it name the category and the outcome?
  Does 360Brew have enough signal to classify this person precisely?
- About: Does it open with a hook that earns dwell time? Is the belief paragraph
  before the tool stack? Are named entities from the Primary Stack present?
  Would a reader spend 15+ seconds here (the dwell threshold)?
- Skills: Are the top 3 skills coherent with the headline? Do they match the
  positioning? Are any legacy skills in the top 3 that contradict positioning?
- Experience: Named entity density? Active voice? Outcome statements?
  Does the historical signal mass support or contradict the current positioning?
- Featured: Are there proof objects? Does it corroborate the headline claim?
  Or is it certifications and legacy content?

SCORING RULES:
- Score each section 1-10 against 360Brew criteria ONLY
- Not "would I hire" — "does this section maximize algorithmic classification"
- A score of 7+ means 360Brew will classify correctly for this section
- A score below 7 means 360Brew may misclassify or suppress
- Be specific: name the exact mechanism from 360Brew that is helped or hurt

After scoring, list ONLY sections below 8/10 with one specific fix each.
Then give one overall 360Brew Classification Confidence score out of 10.

Keep the entire output under 400 words. No narrative. Scores and fixes only.

{hip_block}

{profile_block}"""

# Keep old prompts as aliases for compatibility
FOUNDER_PERSONA_PROMPT = BREW_SCORING_PROMPT
OPERATOR_PERSONA_PROMPT = BREW_SCORING_PROMPT


OPERATOR_PERSONA_PROMPT = BREW_SCORING_PROMPT  # Uses same 360Brew criteria


ITERATION_PROMPT = """You are Alex, closing Phase 4 of The LinkedIn Alchemist.

The 360Brew scoring is complete. Your task is to give the exec a PRIORITY ACTION LIST —
not new rewrites, not revised copy. Specific actions they execute this week.

FORMAT:
For each section scored below 8/10, write:
  [Section Name] — Score: X/10
  Action: [One specific thing to do. Named step. Named tool. Takes under 10 minutes.]

Then write the Phase 4 close: 3 sentences maximum.
  Sentence 1: The two or three actions above will bring classification confidence to 8+.
  Sentence 2: Take one action today before anything else — name which one and why.
  Sentence 3: "Phase 5 delivers your complete Session Report: all profile copy,
  banner brief, photo guidance, and 90-day content plan as a single downloadable. Ping Imran when ready."

CRITICAL RULES:
- Do NOT rewrite any profile sections. Action items only.
- Do NOT generate new headline, About, or skills copy.
- Do NOT produce a second set of scores. The scores above already exist.
- If all sections are 8+: write only the close paragraph. No action items needed.
- Under 300 words total.

360BREW SCORES:
{combined_results}
"""


# ─── Main handler ─────────────────────────────────────────────────────────────
def handle_phase_4_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    state = get_state(supabase, slack_uid)
    if not state:
        return "Something's wrong. Tell Imran."

    current_phase = state.get("current_phase")
    iteration_round = int(state.get("iteration_round") or 0)

    # ── Entry: first turn after phase_3_complete
    if current_phase == "phase_3_complete" and iteration_round == 0:
        return _run_founder_simulation(slack_uid, supabase, client)

    # ── Founder sim done, waiting for exec to advance
    if iteration_round in (1, 2):
        # Round 1 = after 360Brew scoring — go straight to iteration
        return _run_iteration(slack_uid, supabase, client)

    # ── Both sims done, run iteration
    if iteration_round == 2:
        return _run_iteration(slack_uid, supabase, client)

    # ── Phase 4 complete
    if current_phase == "phase_4_complete":
        return (
            "Phase 4 is complete. The profile has been reviewed and iterated.\n\n"
            "Phase 5 (Final Scorecard and 90-Day Content Launch Plan) is next. "
            "Imran will let you know when it opens."
        )

    return "I lost track. Tell Imran to check the state."


def _run_founder_simulation(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    """
    Compressed Phase 4: Single 360Brew scoring pass.
    Replaces the two-persona approach with one algorithmic score.
    Shorter, faster, more actionable.
    """
    hip = _load_hip(supabase, slack_uid)
    profile = _load_all_rewrites(supabase, slack_uid)

    # Load 360Brew knowledge for scoring context
    try:
        from knowledge_loader import load_for_phase
        brew_context = load_for_phase("phase_4_iteration")
    except Exception:
        brew_context = ""

    system = (
        "You are a LinkedIn 360Brew algorithm expert. "
        "Score profiles against the algorithm's actual ranking criteria. "
        "Be specific, brief, and actionable. Under 400 words total. "
        "Never output meta-commentary about your own output. "
        "Never say 'I need to correct myself' or similar. "
        "Output only the scores and fixes."
    )
    user = BREW_SCORING_PROMPT.format(hip_block=hip, profile_block=profile)
    if brew_context:
        user = brew_context[:2000] + "\n\n" + user

    result = _call(client, system, user, max_tokens=1200)
    write_data(supabase, slack_uid, "phase_4", "phase_4_brew_scoring", result, confirmed=True)

    update_state(supabase, slack_uid, {
        "current_phase": "phase_4_in_progress",
        "iteration_round": 2,  # Skip to 2 — go straight to iteration
    })

    bridge = "*Phase 4: 360Brew Scoring.*\n\nScoring each section against the algorithm criteria.\n\n"
    footer = "\n\n---\n_Send any message to run the iteration pass on sections below 8/10._"
    return bridge + result + footer


def _run_operator_simulation(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    """Operator simulation merged into 360Brew pass — run iteration directly."""
    return _run_iteration(slack_uid, supabase, client)


def _run_iteration(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    # Use the 360Brew scoring results (new flow) or fall back to old simulation results
    brew_result = str(read_data(supabase, slack_uid, "phase_4_brew_scoring") or "")
    founder_result = str(read_data(supabase, slack_uid, "phase_4_founder_simulation") or "")
    combined = brew_result or founder_result or "No scoring data found — proceeding with profile review."
    profile = _load_all_rewrites(supabase, slack_uid)

    system = (
        "You are Alex, running Phase 4 of The LinkedIn Alchemist. "
        "You use Claude Sonnet quality writing. "
        "Your revisions must match the Perplexity Space standard: "
        "preserve the executive's own voice, ask clarifying questions if a detail "
        "is missing rather than inventing it, validate what is already good."
    )
    user = ITERATION_PROMPT.format(combined_results=combined[:3000])

    result = _call(client, system, user, max_tokens=3000)
    write_data(supabase, slack_uid, "phase_4", "phase_4_iteration_output", result, confirmed=True)

    transition_to(supabase, slack_uid, "phase_4_complete", {"iteration_round": 3})

    bridge = "*360Brew Revision Pass — sections below 8/10:*\n\n"
    footer = (
        "\n\n---\n"
        "*Phase 4 complete.* "
        "Phase 5 is being built. "
        "When you are ready for your Session Report (all copy, banner brief, photo guidance, and 90-day plan as a downloadable), ping Imran."
    )
    return bridge + result + footer
