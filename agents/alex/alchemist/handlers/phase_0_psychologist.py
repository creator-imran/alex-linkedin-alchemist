"""
Alex — Phase 0 Handler (Psychologist Engine)
=============================================
Orchestrates the 5 dimensions x 1 deep question = 5 anchor questions.

Single-question flow per dimension:
  1. Ask the deep contextual question (Robert California voice, A-F options)
  2. Exec answers
  3. Synthesize what their answer reveals about them
  4. Soft confirmation: if exec corrects, re-synthesize; otherwise advance
  5. Move to next dimension or phase_0_complete
"""

import os
from typing import Dict, List, Optional, Tuple

from openai import OpenAI
from supabase import Client

from prompt_assembler import (
    assemble_system_prompt,
    PHASE_0_DIMENSIONS_LITE,
)
from phase_state import (
    PHASE_0_DIMENSIONS,
    get_dimension_by_phase,
    get_state,
    update_state,
    advance_phase_0_question,
    transition_to,
)
from session_data import (
    write_data,
    read_data,
    get_phase_0_progress,
)
from voice_standards import VOICE_STANDARDS_BLOCK, SLACK_FORMAT_SPEC
from question_validator import (
    scan_output,
    build_corrective_feedback,
)


MODEL = "anthropic/claude-sonnet-4.6"
MAX_RETRIES_ON_VALIDATION_FAIL = 2


def _llm_call(
    openai_client: OpenAI,
    system_prompt: str,
    user_message: str,
    must_have_options: bool = False,
    max_tokens: int = 2500,
) -> str:
    """Call Opus 4.7 with validation retry. Returns final text."""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]
    last_text = ""
    for attempt in range(MAX_RETRIES_ON_VALIDATION_FAIL + 1):
        resp = openai_client.chat.completions.create(
            model=MODEL,
            messages=messages,
            max_tokens=max_tokens,
        )
        text = resp.choices[0].message.content.strip()
        last_text = text
        scan = scan_output(text, must_have_options=must_have_options)
        if scan["is_acceptable"]:
            return scan["auto_fixed_text"]
        if attempt < MAX_RETRIES_ON_VALIDATION_FAIL:
            corrective = build_corrective_feedback(scan)
            bw = scan["banned_words"]
            mo = scan["missing_options"]
            print(f"[alex.phase_0] validation failed (attempt {attempt+1}): {bw} | missing options: {mo}")
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": corrective})
        else:
            print(f"[alex.phase_0] validation failed final attempt — returning best effort")
    return scan_output(last_text, must_have_options=False)["auto_fixed_text"]


# Main entry point
def handle_phase_0_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    openai_client: OpenAI,
) -> str:
    """
    Single-question-per-dimension flow.

    Branches:
      A. Just entered phase_0_dim_1 (gate just cleared): ask Q for dim 1
      B. In phase_0_dim_N waiting for answer: store answer, generate synthesis
      C. In phase_0_synthesis_dim_N: if corrective, re-synthesize; else advance to next dim Q
      D. phase_0_complete already
    """
    state = get_state(supabase, slack_uid)
    if not state:
        return "Something is wrong with my state. Hold a moment while I reset."

    current_phase = state["current_phase"]
    dim = state.get("phase_0_dimension") or 0
    q = state.get("phase_0_question_in_dimension") or 0
    progress = get_phase_0_progress(supabase, slack_uid)

    # Case A: just transitioned into phase_0_dim_1 (q=0 means question not yet asked)
    if current_phase.startswith("phase_0_dim_") and q == 0:
        active_dim = max(dim, 1)
        update_state(supabase, slack_uid, {
            "phase_0_dimension": active_dim,
            "phase_0_question_in_dimension": 1,
            "current_phase": f"phase_0_dim_{active_dim}",
        })
        return _generate_question(active_dim, progress, openai_client)

    # Case B: exec is answering the dimension question
    if current_phase.startswith("phase_0_dim_") and dim >= 1 and q == 1:
        answer_key = f"phase_0_dim_{dim}_answer"
        write_data(supabase, slack_uid, current_phase, answer_key, inbound_message, step="answer", confirmed=True)
        progress = get_phase_0_progress(supabase, slack_uid)
        return _generate_synthesis(slack_uid, dim, progress, supabase, openai_client)

    # Case C: synthesis sent, exec is replying
    if current_phase == f"phase_0_synthesis_dim_{dim}":
        if _is_corrective(inbound_message):
            write_data(
                supabase, slack_uid, current_phase,
                f"phase_0_dim_{dim}_correction",
                inbound_message, step="correction", confirmed=True,
            )
            progress = get_phase_0_progress(supabase, slack_uid)
            return _generate_synthesis(
                slack_uid, dim, progress, supabase, openai_client,
                with_correction=True, correction_text=inbound_message,
            )
        return _advance_after_synthesis(slack_uid, dim, supabase, openai_client)

    # Case D: phase_0_complete — redirect to Phase 1
    if current_phase == "phase_0_complete":
        return (
            "Phase 0 is already complete. "
            "Type *begin audit* to start your 360Brew Audit now."
        )

    return "I lost track of where we are. Tell me what you want to do and I will catch up."


# Helpers
def _generate_question(
    dim_idx: int,
    progress: Dict,
    openai_client: OpenAI,
) -> str:
    dimension = next(d for d in PHASE_0_DIMENSIONS if d["index"] == dim_idx)
    system_prompt = assemble_system_prompt(
        current_phase=f"phase_0_dim_{dim_idx}",
        persona_active="robert_california",
        progress=progress,
        dimension_meta=dimension,
    )
    pdf_text = str(progress.get("linkedin_pdf_text") or "")[:6000]
    pdf_context_block = (
        f"\n\nReference — exec's LinkedIn profile (PDF text):\n{pdf_text}\n"
        if pdf_text else ""
    )
    user_message = (
        "Generate the dimension question now. "
        "OUTPUT FORMAT — follow exactly:\n"
        "Line 1: One emoji + bold dimension header, e.g.: 🧭 *Dimension 1 of 5: Origin Story*\n"
        "Blank line.\n"
        "Lines 2-4: Your observation + question setup. Plain prose. 2-4 sentences. "
        "No asterisks, no bold, no emoji inside this prose.\n"
        "Then this exact divider on its own line: ──────────\n"
        "Then each option on its own line in Slack blockquote + bold label format:\n"
        "> *A.* [option text, 25-40 words]\n"
        "> *B.* [option text]\n"
        "> *C.* [option text]\n"
        "> *D.* [option text]\n"
        "> *E.* [option text]\n"
        "> *F.* Write your own.\n"
        "EMOJI MAP: Dim1=🧭 Dim2=🧠 Dim3=💡 Dim4=🎯 Dim5=🔄\n"
        "Zero em dashes. Zero bold inside option text. Zero emojis except header."
    
        + pdf_context_block
    )
    result = _llm_call(
        openai_client, system_prompt, user_message,
        must_have_options=True, max_tokens=2000,
    )
    return result


def _generate_synthesis(
    slack_uid: str,
    dim_idx: int,
    progress: Dict,
    supabase: Client,
    openai_client: OpenAI,
    with_correction: bool = False,
    correction_text: str = "",
) -> str:
    dimension = next(d for d in PHASE_0_DIMENSIONS if d["index"] == dim_idx)
    answer = progress["dimensions"].get(dim_idx, {}).get("answer") or ""

    system_prompt = assemble_system_prompt(
        current_phase="phase_0_synthesis",
        persona_active="robert_california",
        progress=progress,
        dimension_meta=dimension,
        synthesis_data={"answer": str(answer)},
    )
    # ── Multi-option resolver + content-aware synthesis ────────────────────────
    import re as _re
    stored_answer = str(answer)

    # Load question text stored during question generation
    _qt = read_data(supabase, slack_uid, f"phase_0_dim_{dim_idx}_question_text")
    last_question = str(_qt) if _qt else ""

    # Parse multi-option selections: "A,B,C" / "A and B" / "A/B" / "A B"
    _letters = list(dict.fromkeys(
        [m.upper() for m in _re.findall(r'\b([A-Fa-f])\b', stored_answer)]
    ))

    # Extract content for each selected letter from the question text
    _option_contents = []
    if _letters and last_question:
        for _ltr in _letters:
            # Match: "> *A.* text" or "A. text" up to next option or end
            _opt_pat = _re.compile(
                r'(?:>\s*\*?' + _ltr + r'[.*)]\*?\s*|^\s*' + _ltr + r'[.)\-]\s*)(.+?)(?=(?:>\s*\*?[A-F][.*)]|^\s*[A-F][.)\-])|$)',
                _re.MULTILINE | _re.DOTALL | _re.IGNORECASE,
            )
            _m = _opt_pat.search(last_question)
            if _m:
                _option_contents.append(f"Option {_ltr}: {_m.group(1).strip()[:350]}")

    if _option_contents:
        _opts_text = "\n".join(_option_contents)
        _selected_str = ", ".join(_letters)
        user_message = (
            "Synthesize this dimension now.\n"
            f"The executive selected: {_selected_str}.\n\n"
            "Here is what each selected option said:\n"
            + _opts_text +
            "\n\nWrite the synthesis based on the CONTENT of those options — "
            "what they reveal about this person. Do not comment on how many options "
            "they chose or the act of selecting. "
            "Committed, specific, Robert California voice. 3-5 sentences. "
            "End with: \"If that reading is wrong, tell me now. "
            "Otherwise we move to [Next Dimension name].\"\n\n"
            "Synthesis format: start with ✅ *[Dimension Name] — Reading*, then prose."
        )
    else:
        user_message = (
            "Synthesize this dimension now.\n"
            "The exec responded: " + repr(stored_answer) + ".\n"
            "Synthesize what this reveals. Robert California voice. Committed. "
            "3-5 sentences. End with: \"If that reading is wrong, tell me now. "
            "Otherwise we move to [Next Dimension name].\"\n\n"
            "Synthesis format: start with ✅ *[Dimension Name] — Reading*, then prose."
        )
    if with_correction:
        user_message += f"\n\nThe executive corrected your previous synthesis with: \"{correction_text}\". Incorporate that correction."

    synthesis_text = _llm_call(
        openai_client, system_prompt, user_message,
        must_have_options=False, max_tokens=1500,
    )

    write_data(
        supabase, slack_uid, f"phase_0_dim_{dim_idx}",
        f"phase_0_dim_{dim_idx}_synthesis",
        synthesis_text, step="synthesis", confirmed=True,
    )

    update_state(supabase, slack_uid, {"current_phase": f"phase_0_synthesis_dim_{dim_idx}"})

    # Auto-advance: chain next question immediately after synthesis.
    # No explicit confirmation tap needed. If exec wants to correct, they reply
    # to the synthesis message; otherwise the next question is already there.
    next_dim = dim_idx + 1
    if next_dim <= 5:
        next_question = _generate_question(next_dim, progress, openai_client)
        # Store question text for next dimension synthesis
        write_data(
            supabase, slack_uid, f"phase_0_dim_{next_dim}",
            f"phase_0_dim_{next_dim}_question_text",
            next_question, step="question", confirmed=False,
        )
        update_state(supabase, slack_uid, {
            "current_phase": f"phase_0_dim_{next_dim}",
            "phase_0_dimension": next_dim,
            "phase_0_question_in_dimension": 1,
        })
        return synthesis_text + "\n\n" + next_question
    else:
        return synthesis_text


def _advance_after_synthesis(
    slack_uid: str,
    just_completed_dim: int,
    supabase: Client,
    openai_client: OpenAI,
) -> str:
    """Mark dim confirmed, advance to next dim Q1 or phase_0_complete."""
    write_data(
        supabase, slack_uid, f"phase_0_dim_{just_completed_dim}",
        f"phase_0_dim_{just_completed_dim}_confirmed",
        True, confirmed=True,
    )

    if just_completed_dim < 5:
        next_dim = just_completed_dim + 1
        update_state(supabase, slack_uid, {
            "current_phase": f"phase_0_dim_{next_dim}",
            "phase_0_dimension": next_dim,
            "phase_0_question_in_dimension": 1,
        })
        progress = get_phase_0_progress(supabase, slack_uid)
        return _generate_question(next_dim, progress, openai_client)

    transition_to(supabase, slack_uid, "phase_0_complete", {
        "phase_0_dimension": 5,
        "phase_0_question_in_dimension": 0,
    })
    progress = get_phase_0_progress(supabase, slack_uid)
    system_prompt = assemble_system_prompt(
        current_phase="phase_0_complete",
        persona_active="robert_california",
        progress=progress,
    )
    user_message = (
        "Write the Phase 0 closing message now. Structure it in two parts:\n\n"
        "PART 1 — HIP Summary Card (always first).\n"
        "A compact 5-line recap of what we just mapped, one line per dimension. "
        "Use this exact format:\n"
        "*Origin:* [1-sentence synthesis of Dimension 1]\n"
        "*Unfair Advantage:* [1-sentence synthesis of Dimension 2]\n"
        "*Belief System:* [1-sentence synthesis of Dimension 3]\n"
        "*Audience:* [1-sentence synthesis of Dimension 4]\n"
        "*Transformation Offered:* [1-sentence synthesis of Dimension 5]\n\n"
        "PART 2 — Closing observation.\n"
        "2-3 sentences in Robert California voice naming the one tension or pattern "
        "you noticed across the five answers that the exec might not have seen themselves. "
        "Specific, committed, no hedging.\n\n"
        "End with this exact line (no variation):\n"
        "Type *begin audit* to start your 360Brew Audit now."
    )
    return _llm_call(
        openai_client, system_prompt, user_message,
        must_have_options=False, max_tokens=1500,
    )


# Corrective intent detection
CORRECTIVE_KEYWORDS = [
    "no,", "not quite", "actually,", "that is wrong", "not right",
    "you missed", "you got that wrong", "not exactly", "let me clarify",
    "re-do", "redo", "wrong on", "incorrect", "rewrite",
    "i would say", "more like", "what i meant",
]


def _is_corrective(message: str) -> bool:
    if not message:
        return False
    lower = message.lower().strip()
    if len(lower) < 10:
        return False
    return any(kw in lower for kw in CORRECTIVE_KEYWORDS)
