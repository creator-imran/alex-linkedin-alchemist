"""
Alex — Phase 2 Positioning Handler
=====================================
Steps 3A (Positioning Sentence), 3B (Named Entity Stack), 3C (Tone Decision).

Each step delivers options → waits for exec to lock one → advances.

State machine:
  phase_1_complete → step_3a → step_3b → step_3c → phase_2_complete

The exec's input per step:
  - A letter or number to pick one of the delivered options
  - Or any text that starts with the option identifier
  - "adjust" or explicit correction → re-deliver with the correction incorporated
  - "move on" / "lock" / "yes" / "confirmed" → advance to next step
"""

import os
import sys
from typing import Optional

from openai import OpenAI
from supabase import Client

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ALCH_DIR = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _ALCH_DIR)

from phase_state import get_state, update_state, transition_to
from session_data import write_data, read_data, get_phase_0_progress
from question_validator import scan_output
from voice_standards import VOICE_STANDARDS_BLOCK


MODEL = "anthropic/claude-sonnet-4.6"


# ─── Shared LLM call ─────────────────────────────────────────────────────────
def _call(client: OpenAI, system: str, user: str, max_tokens: int = 1800) -> str:
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=max_tokens,
    )
    text = (resp.choices[0].message.content or '').strip()
    return scan_output(text, must_have_options=False)["auto_fixed_text"]


# ─── HIP reader ──────────────────────────────────────────────────────────────
def _build_hip_summary(supabase: Client, slack_uid: str) -> str:
    """Build a compact HIP block from session_data."""
    progress = get_phase_0_progress(supabase, slack_uid)
    name = progress.get("exec_full_name") or "the executive"

    dim_names = {
        1: "Origin Story",
        2: "Unfair Advantage",
        3: "Belief System",
        4: "Audience",
        5: "Transformation",
    }
    lines = [f"Executive: {name}", ""]
    for idx in range(1, 6):
        dim = progress["dimensions"].get(idx, {})
        ans = str(dim.get("q1_answer") or "(not captured)")[:200]
        synth = str(dim.get("synthesis") or "(no synthesis)")[:400]
        lines.append(f"Dim {idx} — {dim_names[idx]}")
        lines.append(f"  Answer: {ans}")
        lines.append(f"  Synthesis: {synth}")
        lines.append("")

    audit = _get_audit_summary(supabase, slack_uid)
    if audit:
        lines.append("Phase 1 Audit Key Findings:")
        lines.append(audit)

    return "\n".join(lines)


def _get_audit_summary(supabase: Client, slack_uid: str) -> str:
    """Pull the Phase 1 classification diagnosis as positioning context."""
    diagnosis = read_data(supabase, slack_uid, "phase_1_classification_diagnosis")
    if diagnosis:
        return str(diagnosis)[:800]
    return ""


# ─── Step 3A — Positioning Sentence ─────────────────────────────────────────
STEP_3A_SYSTEM = """{voice_standards}

You are Robert California, Phase 2 of The LinkedIn Alchemist: Positioning Decisions.

Step 3A: The Positioning Sentence.

This is the single sentence that controls every rewrite decision in Phase 3.
Every headline variant, every About paragraph, every skills choice is checked against it.

**YOUR TASK:**
Read the HIP and the Phase 1 audit classification diagnosis carefully.
Deliver exactly 3 positioning sentence variants. No more, no less.
Then state your recommendation (one sentence, committed, no hedging).
End with: "Which one? Or tell me what to adjust."

**VARIANT FORMAT:**
Each variant starts on its own line with "1.", "2.", "3."
Each is 20-40 words.
Each follows a different structural pattern:
  - Variant 1: The Contrast Pattern ("Most X do Y. I Z.")
  - Variant 2: The Infrastructure Pattern ("I [verb] [specific output] using [stack], so [buyer] can [outcome] without [pain].")
  - Variant 3: The Category Pattern ("[Rare/new category name] — [evidence that earns the claim].")

All three use named entities from the exec's Primary Stack (n8n, Claude, OpenClaw, etc.).
All three name a specific buyer (founders, CMOs, revenue leaders — be specific).
All three surface the transformation from HIP Dimension 5.

ZERO em dashes. ZERO en dashes. Under 40 words per variant.
"""

STEP_3A_USER = """The HIP and audit context:

{hip_summary}

Deliver the 3 positioning sentence variants now.
"""

STEP_3A_ADJUST_USER = """The exec responded: "{exec_message}"

Previous variants delivered:
{previous_variants}

Incorporate their feedback. Re-deliver 3 positioning sentence variants.
If they picked one variant and want minor adjustment, refine that one and deliver it
as all 3 variants showing the progression.
"""


def run_step_3a(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
    is_adjustment: bool = False,
) -> str:
    hip = _build_hip_summary(supabase, slack_uid)
    system = STEP_3A_SYSTEM.format(voice_standards=VOICE_STANDARDS_BLOCK)

    if is_adjustment:
        prev = read_data(supabase, slack_uid, "phase_2_step_3a_variants") or ""
        user = STEP_3A_ADJUST_USER.format(
            exec_message=inbound_message,
            previous_variants=str(prev)[:800],
        )
    else:
        user = STEP_3A_USER.format(hip_summary=hip)

    text = _call(client, system, user, max_tokens=1200)

    # Store variants for potential adjustment
    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3a_variants", text)
    update_state(supabase, slack_uid, {"positioning_step": "step_3a_in_progress"})

    return text


def lock_step_3a(slack_uid: str, locked_text: str, supabase: Client) -> None:
    write_data(supabase, slack_uid, "phase_2", "phase_2_positioning_sentence", locked_text, confirmed=True)
    update_state(supabase, slack_uid, {"positioning_step": "step_3a_complete"})


# ─── Step 3B — Named Entity Stack ───────────────────────────────────────────
STEP_3B_SYSTEM = """{voice_standards}

You are Robert California, Phase 2 Step 3B: Named Entity Stack.

The positioning sentence is locked. Now we lock the stack.

**YOUR TASK:**
Deliver the Named Entity Stack in three tiers.

Tier 1 — Primary Stack (4-6 entities, must appear in headline + About + top 3 skills):
  For each entity: name it and one sentence on why it earns Primary placement.

Tier 2 — Secondary Stack (entities for About tool paragraph, experience bullets, skills 4-10):
  For each: name and one clause on what signal it adds.

Tier 3 — Do-Not-Add List (tools exec mentioned that contradict current positioning or belong to an old era):
  For each: name it and one sentence on why it is excluded.

After all three tiers, state: "This is the stack. Nothing goes into the profile that is not on one of the first two lists. Agreed?"

The exec responds "agreed" or "adjust [specific thing]".

RULES:
- Only name tools/entities visible in the HIP or Phase 1 PDF.
- Primary Stack must have at least one infrastructure-layer tool (n8n, OpenClaw, workflow automation).
- Tier 3 must explicitly name legacy tools that belong to a prior era (e.g., skills from 2019 positioning).
- Do not invent entities. Do not add aspirational tools the exec has not used professionally.
"""

STEP_3B_USER = """Positioning sentence locked: {positioning_sentence}

HIP context:
{hip_summary}

Deliver the Named Entity Stack now.
"""


def run_step_3b(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
    is_adjustment: bool = False,
) -> str:
    hip = _build_hip_summary(supabase, slack_uid)
    pos_sentence = read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "(not locked yet)"
    system = STEP_3B_SYSTEM.format(voice_standards=VOICE_STANDARDS_BLOCK)

    if is_adjustment:
        prev = read_data(supabase, slack_uid, "phase_2_step_3b_stack") or ""
        user = f"The exec said: \"{inbound_message}\"\n\nPrevious stack:\n{str(prev)[:600]}\n\nRevise accordingly."
    else:
        user = STEP_3B_USER.format(positioning_sentence=pos_sentence, hip_summary=hip)

    text = _call(client, system, user, max_tokens=1400)
    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3b_stack", text)
    update_state(supabase, slack_uid, {"positioning_step": "step_3b_in_progress"})
    return text


def lock_step_3b(slack_uid: str, locked_text: str, supabase: Client) -> None:
    write_data(supabase, slack_uid, "phase_2", "phase_2_entity_stack", locked_text, confirmed=True)
    update_state(supabase, slack_uid, {"positioning_step": "step_3b_complete"})


# ─── Step 3C — Tone Decision ─────────────────────────────────────────────────
STEP_3C_SYSTEM = """{voice_standards}

You are Robert California, Phase 2 Step 3C: Tone Decision.

The positioning sentence and entity stack are locked. Final step: lock the voice.

**YOUR TASK:**
Recommend one primary tone archetype. Name one secondary archetype for supporting content.
Then give three concrete examples of what the primary archetype looks like in practice
for this specific executive.

The four archetypes:
  The Operator: short declarative sentences, active verb first, outcomes before method.
  The Thinker: medium sentences with one pivot per sentence (not X, but Y), qualified claims.
  The Practitioner: dense with named entities, evidence-forward, metrics preferred over narrative.
  The Architect: moves between macro system and micro node, paragraph-level thinking.

**FORMAT:**
State your recommendation: "Primary: [archetype]."
State the secondary: "Secondary: [archetype] — where it appears."
Then: "What this means in practice:" followed by three bullet points, each a concrete
example of what the first sentence of a section looks like in this archetype.
End with: "Lock this, or adjust?"

Be decisive. One recommendation. Not "it depends."
"""

STEP_3C_USER = """Positioning sentence: {positioning_sentence}
Entity stack context: {stack_preview}
HIP Dimension 2 (Unfair Advantage): {dim2_synthesis}
HIP Dimension 3 (Belief System): {dim3_synthesis}

Deliver the tone recommendation now.
"""


def run_step_3c(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
    is_adjustment: bool = False,
) -> str:
    progress = get_phase_0_progress(supabase, slack_uid)
    pos_sentence = read_data(supabase, slack_uid, "phase_2_positioning_sentence") or ""
    stack = read_data(supabase, slack_uid, "phase_2_entity_stack") or ""
    dim2 = str(progress["dimensions"].get(2, {}).get("synthesis") or "")[:300]
    dim3 = str(progress["dimensions"].get(3, {}).get("synthesis") or "")[:300]

    system = STEP_3C_SYSTEM.format(voice_standards=VOICE_STANDARDS_BLOCK)

    if is_adjustment:
        prev = read_data(supabase, slack_uid, "phase_2_step_3c_tone") or ""
        user = f"The exec said: \"{inbound_message}\"\n\nPrevious recommendation:\n{str(prev)[:400]}\n\nRevise accordingly."
    else:
        user = STEP_3C_USER.format(
            positioning_sentence=pos_sentence,
            stack_preview=str(stack)[:400],
            dim2_synthesis=dim2,
            dim3_synthesis=dim3,
        )

    text = _call(client, system, user, max_tokens=900)
    write_data(supabase, slack_uid, "phase_2", "phase_2_step_3c_tone", text)
    update_state(supabase, slack_uid, {"positioning_step": "step_3c_in_progress"})
    return text


def lock_step_3c(slack_uid: str, locked_text: str, supabase: Client) -> None:
    write_data(supabase, slack_uid, "phase_2", "phase_2_tone_decision", locked_text, confirmed=True)
    update_state(supabase, slack_uid, {"positioning_step": "step_3c_complete"})


# ─── Phase 2 closing message ─────────────────────────────────────────────────
PHASE_2_CLOSE_SYSTEM = """{voice_standards}

You are Robert California. Phase 2 is done. Positioning is locked.

Write a closing message: 3-4 sentences maximum, Robert California voice.
Name the three things just locked (positioning sentence, stack, tone).
End with: "Phase 3 begins with the Headline. Not online yet — Imran will let you know."

Do not summarize what each decision was. Just name them as done.
"""


def run_phase_2_close(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    pos = read_data(supabase, slack_uid, "phase_2_positioning_sentence") or ""
    system = PHASE_2_CLOSE_SYSTEM.format(voice_standards=VOICE_STANDARDS_BLOCK)
    user = f"Positioning sentence locked: {str(pos)[:100]}. Stack locked. Tone locked. Write the closing message."
    text = _call(client, system, user, max_tokens=400)
    transition_to(supabase, slack_uid, "phase_2_complete", {"positioning_step": "phase_2_complete"})
    return text


# ─── Intent detection ────────────────────────────────────────────────────────
LOCK_KEYWORDS = {"agreed", "locked", "lock it", "confirmed", "yes", "correct",
                 "that one", "move on", "go ahead", "perfect", "done"}
ADJUST_KEYWORDS = {"adjust", "change", "not quite", "actually", "instead",
                   "rather", "different", "modify", "tweak", "no,"}


def _is_lock(message: str) -> bool:
    lower = message.lower().strip()
    if len(lower) < 3:
        return True  # single letter pick = lock
    return any(kw in lower for kw in LOCK_KEYWORDS)


def _is_adjust(message: str) -> bool:
    lower = message.lower().strip()
    return any(kw in lower for kw in ADJUST_KEYWORDS)


def _extract_pick(message: str) -> Optional[str]:
    """If exec sent 'I pick 2' or just '2' or 'option 2', extract the pick text."""
    lower = message.lower().strip()
    if lower in {"1", "2", "3", "a", "b", "c"}:
        return lower
    for prefix in ("i pick ", "option ", "variant ", "pick "):
        if lower.startswith(prefix):
            return lower[len(prefix):].strip()
    return None



def _resolve_variant_text(pick: str, variants_block: str) -> Optional[str]:
    """
    Given a pick like "1", "2", "3", "A", "B", "C" and the variants block
    delivered to the exec, extract the full text of the chosen variant.
    """
    if not variants_block or not pick:
        return None

    pick_lower = pick.strip().lower()
    # Map letters to numbers
    letter_map = {"a": "1", "b": "2", "c": "3"}
    pick_num = letter_map.get(pick_lower, pick_lower)

    lines = variants_block.split("\n")
    in_variant = False
    variant_lines = []
    current_num = None

    for line in lines:
        stripped = line.strip()
        # Detect variant start: "1.", "2.", "3." at start of line
        for n in ["1", "2", "3"]:
            if stripped.startswith(f"{n}.") or stripped.startswith(f"{n} "):
                current_num = n
                in_variant = (current_num == pick_num)
                if in_variant:
                    variant_lines = [stripped[2:].strip()]
                break
        else:
            if in_variant and stripped and not stripped.startswith(("Recommendation", "Pick", "Which")):
                variant_lines.append(stripped)
            elif in_variant and (stripped.startswith("Recommendation") or stripped.startswith("Pick")):
                in_variant = False

    result = " ".join(variant_lines).strip()
    return result if len(result) > 20 else None

# ─── Main dispatcher ──────────────────────────────────────────────────────────
def handle_phase_2_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    state = get_state(supabase, slack_uid)
    if not state:
        return "I lost track of the session. Tell Imran and he can reset."

    step = state.get("positioning_step") or "not_started"

    # ── Entry point (first turn after phase_1_complete)
    if step in ("not_started", "phase_1_complete"):
        opening = (
            "Three things to lock before a word of your profile changes.\n\n"
            "The Positioning Sentence. The Named Entity Stack. The Tone.\n\n"
            "In that order. Each one confirmed before the next begins.\n\n"
            "*Step 1 of 3: The Positioning Sentence.*\n"
            "This sentence is the test every rewrite must pass. "
            "Giving you three options. Take a moment with them."
        )
        variants = run_step_3a(slack_uid, inbound_message, supabase, client)
        return f"{opening}\n\n{variants}"

    # ── Step 3A active
    if step == "step_3a_in_progress":
        if _is_adjust(inbound_message):
            return run_step_3a(slack_uid, inbound_message, supabase, client, is_adjustment=True)
        # FIX: resolve full variant text before locking
        pick = _extract_pick(inbound_message) or inbound_message
        # Try to resolve full variant text from stored variants
        stored_variants = str(read_data(supabase, slack_uid, "phase_2_step_3a_variants") or "")
        full_text = _resolve_variant_text(pick, stored_variants) or pick
        lock_step_3a(slack_uid, full_text, supabase)
        bridge = (
            f"Locked.\n\n"
            f"*Step 2 of 3: Named Entity Stack.*\n"
            f"Every named entity in your profile comes from this list. "
            f"Nothing else goes in. Delivering the stack now."
        )
        stack = run_step_3b(slack_uid, inbound_message, supabase, client)
        return f"{bridge}\n\n{stack}"

    # ── Step 3A complete, 3B not started
    if step == "step_3a_complete":
        bridge = (
            "*Step 2 of 3: Named Entity Stack.*\n"
            "Delivering the stack now."
        )
        stack = run_step_3b(slack_uid, inbound_message, supabase, client)
        return f"{bridge}\n\n{stack}"

    # ── Step 3B active
    if step == "step_3b_in_progress":
        if _is_adjust(inbound_message):
            return run_step_3b(slack_uid, inbound_message, supabase, client, is_adjustment=True)
        pick = _extract_pick(inbound_message) or inbound_message
        lock_step_3b(slack_uid, pick, supabase)
        bridge = (
            f"Stack locked.\n\n"
            f"*Step 3 of 3: Tone Decision.*\n"
            f"The voice that governs every line of Phase 3. "
            f"One recommendation. Coming now."
        )
        tone = run_step_3c(slack_uid, inbound_message, supabase, client)
        return f"{bridge}\n\n{tone}"

    # ── Step 3C active
    if step == "step_3c_in_progress":
        if _is_adjust(inbound_message):
            return run_step_3c(slack_uid, inbound_message, supabase, client, is_adjustment=True)
        pick = _extract_pick(inbound_message) or inbound_message
        lock_step_3c(slack_uid, pick, supabase)
        return run_phase_2_close(slack_uid, supabase, client)

    # ── Phase 2 complete
    if step in ("step_3c_complete", "phase_2_complete"):
        return (
            "Phase 2 is complete. Positioning sentence, stack, and tone are locked.\n\n"
            "Phase 3 (Profile Rewrites) is not online yet. Imran will let you know."
        )

    return "I'm not sure where we are in Phase 2. Tell Imran and he can check the state."
