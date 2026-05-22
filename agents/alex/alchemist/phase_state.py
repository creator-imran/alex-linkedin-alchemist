"""
Alex — Phase State Machine
==========================
Owns every state transition and persists state to Supabase per turn.
No in-memory caching — every read goes to Supabase, every write commits
before the response is sent. This guarantees session resumability across
days, restarts, and crashes.

State model (current_phase values):
  'welcome'              — welcome cascade hasn't started yet
  'welcome_in_progress'  — sending welcome messages 1..5
  'awaiting_assets'      — welcome done, waiting for LinkedIn PDF + URL
  'phase_0_dim_1'        — Origin Story (1 deep question)
  'phase_0_dim_2'        — Unfair Advantage (1 deep question)
  'phase_0_dim_3'        — Belief System (1 deep question)
  'phase_0_dim_4'        — Audience (1 deep question)
  'phase_0_dim_5'        — Transformation (1 deep question)
  'phase_0_complete'     — all 5 dimensions captured, soft-confirmed
  'phase_1_*'            — (Build Phase 3 territory, not implemented yet)
"""

from datetime import datetime, timezone
from typing import Dict, Optional

from supabase import Client


# All Phase 0 dimensions in order. Each has a name and meta-instructions
# the prompt assembler will use to tell Opus what to ask about.
PHASE_0_DIMENSIONS = [
    {
        "index": 1,
        "key": "origin_story",
        "display_name": "Origin Story",
        "meta_instructions": (
            "Goal: surface the turning point that pushed this executive toward their "
            "current focus. Not a CV walkthrough, not a generic 'tell me your story' "
            "ask. Find the specific realization, role transition, or inflection moment "
            "in their actual career arc that made the current direction inevitable. "
            "Read their PDF: identify a real pivot (e.g. an industry switch, a tools "
            "shift, a function change, a geographic move) and frame the question "
            "around what made THAT specific switch flip. Each A-E option must reference "
            "concrete things from their PDF: company names, role titles, time periods, "
            "or technologies they actually worked with. F is always 'Write your own.'"
        ),
        "questions_per_dimension": 1,
    },
    {
        "index": 2,
        "key": "unfair_advantage",
        "display_name": "Unfair Advantage",
        "meta_instructions": (
            "Goal: identify the specific combination of capabilities, contexts, or "
            "experiences that nobody else in their category has assembled the same "
            "way. Not a single strength: a rare combination. Frame the question to "
            "force them to name what TWO things they pair that other peers at their "
            "level cannot. Each A-E option must be a specific combination drawn from "
            "their PDF: e.g. 'X background combined with Y experience', or 'A skill "
            "plus B industry context'. Use real company names and real domains from "
            "their experience. Generic options like 'broad skill set' fail. F is "
            "always 'Write your own.'"
        ),
        "questions_per_dimension": 1,
    },
    {
        "index": 3,
        "key": "belief_system",
        "display_name": "Belief System",
        "meta_instructions": (
            "Goal: surface the one contrarian conviction they hold that most CMOs or "
            "founders in their category would push back on. Not opinions: a load-bearing "
            "belief. Frame the question as: what is the thing you know is true from "
            "experience that contradicts the accepted wisdom in your field? Each A-E "
            "option must be a specific contrarian position relevant to their actual "
            "category (B2B SaaS, marketing-AI, RevOps, cybersecurity, etc.) inferred "
            "from their PDF and previous answers. Avoid weak framings like 'most people "
            "underestimate X'. F is always 'Write your own.'"
        ),
        "questions_per_dimension": 1,
    },
    {
        "index": 4,
        "key": "audience",
        "display_name": "Audience",
        "meta_instructions": (
            "Goal: identify the SINGLE primary reader their LinkedIn content is "
            "calibrated for. Not a demographic, not 'B2B buyers'. A specific person "
            "in a specific situation making a specific decision. Frame the question as: "
            "who is the single reader whose problem you understand most viscerally, "
            "the one whose frustration you have sat inside personally? Each A-E option "
            "must name a concrete role + company stage + situation (e.g. 'Founder at a "
            "10-50 person B2B SaaS running marketing personally, knowing it is not "
            "scaling, not yet ready to hire'). Generic options like 'CMOs' fail. "
            "F is always 'Write your own.'"
        ),
        "questions_per_dimension": 1,
    },
    {
        "index": 5,
        "key": "transformation",
        "display_name": "Transformation Offered",
        "meta_instructions": (
            "Goal: define what concretely changes in a professional who follows them "
            "for 90 days and actually reads what they post. Not aspiration: observable "
            "shifts. Frame the question as: what changes in someone who follows you "
            "for 90 days, not what you hope happens, what you have seen happen or what "
            "you are building toward? Each A-E option must describe a specific cognitive "
            "or behavioral shift relevant to their target audience (inferred from prior "
            "dimensions): e.g. 'they stop treating marketing as a headcount problem and "
            "start treating it as a systems design problem'. Avoid soft framings like "
            "'they become more strategic'. F is always 'Write your own.'"
        ),
        "questions_per_dimension": 1,
    },
]


def get_dimension_by_phase(phase: str) -> Optional[Dict]:
    """Look up dimension metadata from a state phase like 'phase_0_dim_3'."""
    for dim in PHASE_0_DIMENSIONS:
        if phase == f"phase_0_dim_{dim['index']}":
            return dim
    return None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ─── State read/write ────────────────────────────────────────────────────────
def get_state(supabase: Client, slack_uid: str) -> Optional[Dict]:
    """Read the current state row, or None if it doesn't exist yet."""
    try:
        res = (
            supabase.table("alchemist_state")
            .select("*")
            .eq("slack_uid", slack_uid)
            .execute()
        )
        return res.data[0] if res.data else None
    except Exception as e:
        print(f"[alex.phase_state] get_state error: {e}")
        return None


def ensure_state(supabase: Client, slack_uid: str) -> Dict:
    """Ensure a state row exists. Returns it."""
    state = get_state(supabase, slack_uid)
    if state:
        return state
    new_state = {
        "slack_uid": slack_uid,
        "current_phase": "welcome",
        "welcome_step_index": 0,
        "welcome_sent": False,
        "phase_0_dimension": 0,
        "phase_0_question_in_dimension": 0,
        "awaiting_pdf_upload": False,
        "persona_active": "alex_default",
        "response_count_in_phase": 0,
    }
    try:
        supabase.table("alchemist_state").insert(new_state).execute()
        print(f"[alex.phase_state] Created state for {slack_uid}")
    except Exception as e:
        print(f"[alex.phase_state] ensure_state insert error: {e}")
    return new_state


def update_state(supabase: Client, slack_uid: str, updates: Dict) -> None:
    """Update specific columns. Updates updated_at automatically."""
    try:
        supabase.table("alchemist_state").update(updates).eq("slack_uid", slack_uid).execute()
    except Exception as e:
        print(f"[alex.phase_state] update_state error: {e}")


# ─── Transition helpers ──────────────────────────────────────────────────────
def transition_to(
    supabase: Client,
    slack_uid: str,
    new_phase: str,
    extra_updates: Optional[Dict] = None,
) -> None:
    """Move to a new phase, resetting per-phase counters."""
    updates = {
        "current_phase": new_phase,
        "response_count_in_phase": 0,
    }
    if extra_updates:
        updates.update(extra_updates)
    update_state(supabase, slack_uid, updates)
    print(f"[alex.phase_state] {slack_uid} → {new_phase}")


def increment_response_count(supabase: Client, slack_uid: str) -> int:
    """Increment the response counter for self-check tracking. Returns new count."""
    state = get_state(supabase, slack_uid)
    if not state:
        return 0
    new_count = (state.get("response_count_in_phase") or 0) + 1
    update_state(supabase, slack_uid, {"response_count_in_phase": new_count})
    return new_count


def advance_phase_0_question(supabase: Client, slack_uid: str) -> str:
    """
    Move to the next dimension in Phase 0. Returns the new phase name.

    Single-question-per-dimension flow:
      - if dim == 0 → start at dim 1
      - if dim < 5  → move to dim+1
      - if dim == 5 → move to phase_0_complete
    """
    state = get_state(supabase, slack_uid)
    if not state:
        return "welcome"

    dim = state.get("phase_0_dimension") or 0

    if dim == 0:
        update_state(supabase, slack_uid, {
            "current_phase": "phase_0_dim_1",
            "phase_0_dimension": 1,
            "phase_0_question_in_dimension": 1,
        })
        return "phase_0_dim_1"

    if dim < 5:
        next_dim = dim + 1
        update_state(supabase, slack_uid, {
            "current_phase": f"phase_0_dim_{next_dim}",
            "phase_0_dimension": next_dim,
            "phase_0_question_in_dimension": 1,
        })
        return f"phase_0_dim_{next_dim}"

    update_state(supabase, slack_uid, {
        "current_phase": "phase_0_complete",
        "phase_0_question_in_dimension": 0,
    })
    return "phase_0_complete"
