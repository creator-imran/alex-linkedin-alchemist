"""
Alex — Audit Orchestrator
==========================
Runs the 3-batch audit flow:
  Batch 1: Classification + Headline (text)
  Batch 2: About + Skills + Experience + Featured (text)
  Batch 3: Banner+Top Card + Photo + Activity + Close (vision)

Each batch is a single Opus call producing multiple section findings, which
the handler then splits and persists individually so downstream phases see
the same per-section data shape.
"""

from typing import Dict, List, Optional, Tuple

from openai import OpenAI
from supabase import Client

from session_data import read_data, get_phase_0_progress
from question_validator import scan_output, build_corrective_feedback


MODEL = "anthropic/claude-sonnet-4.6"
MAX_RETRIES_ON_VALIDATION_FAIL = 1


# ─── HIP block (unchanged) ──────────────────────────────────────────────────
def build_hip_block(supabase: Client, slack_uid: str) -> str:
    progress = get_phase_0_progress(supabase, slack_uid)
    name = progress.get("exec_full_name") or "the executive"
    url = progress.get("linkedin_profile_url") or "(not provided)"

    dim_names = {
        1: "Origin Story",
        2: "Unfair Advantage",
        3: "Belief System",
        4: "Audience",
        5: "Transformation Offered",
    }

    lines = [
        f"Executive: {name}",
        f"LinkedIn URL: {url}",
        "",
        "Five-dimension Human Identity Profile:",
    ]
    for idx in range(1, 6):
        dim = progress["dimensions"].get(idx, {})
        ans = dim.get("q1_answer") or "(not captured)"
        synth = dim.get("synthesis") or "(no synthesis)"
        lines.append("")
        lines.append(f"  Dimension {idx} - {dim_names[idx]}")
        lines.append(f"    Answer: {str(ans)[:300]}")
        lines.append(f"    Synthesis: {str(synth)[:600]}")

    return "\n".join(lines)


# ─── Validation-aware Opus calls ────────────────────────────────────────────
def _call_opus_text(
    openai_client: OpenAI,
    system_prompt: str,
    user_message: str,
    max_tokens: int = 2500,
) -> str:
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
        scan = scan_output(text, must_have_options=False)
        if scan["is_acceptable"]:
            return scan["auto_fixed_text"]
        if attempt < MAX_RETRIES_ON_VALIDATION_FAIL:
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": build_corrective_feedback(scan)})
    return scan_output(last_text, must_have_options=False)["auto_fixed_text"]


def _call_opus_vision(
    openai_client: OpenAI,
    system_prompt: str,
    user_text: str,
    screenshots: List[Dict],
    max_tokens: int = 3000,
) -> str:
    user_content = [{"type": "text", "text": user_text}]
    for shot in screenshots:
        user_content.append({
            "type": "image_url",
            "image_url": {"url": shot["data_url"]},
        })
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    last_text = ""
    for attempt in range(MAX_RETRIES_ON_VALIDATION_FAIL + 1):
        try:
            resp = openai_client.chat.completions.create(
                model=MODEL,
                messages=messages,
                max_tokens=max_tokens,
            )
            text = resp.choices[0].message.content.strip()
        except Exception as e:
            print(f"[alex.audit] vision call error: {e}")
            return f"(vision analysis failed: {e})"
        last_text = text
        scan = scan_output(text, must_have_options=False)
        if scan["is_acceptable"]:
            return scan["auto_fixed_text"]
        if attempt < MAX_RETRIES_ON_VALIDATION_FAIL:
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": build_corrective_feedback(scan)})
    return scan_output(last_text, must_have_options=False)["auto_fixed_text"]


# ─── BATCH RUNNERS (new flow) ───────────────────────────────────────────────
def run_batch_1(
    supabase: Client,
    slack_uid: str,
    openai_client: OpenAI,
) -> str:
    """Classification + Headline. Single Opus call, text-only."""
    from audit.audit_prompts import BATCH_1_PROMPT

    hip = build_hip_block(supabase, slack_uid)
    pdf_text = read_data(supabase, slack_uid, "linkedin_pdf_text") or ""
    if len(pdf_text) > 8000:
        pdf_text = pdf_text[:8000] + "\n[...truncated...]"

    system_prompt = "You are Robert California running the 360Brew Audit. Sharp, specific, never sycophantic."
    user_prompt = BATCH_1_PROMPT.format(hip_block=hip, pdf_text=pdf_text)

    return _call_opus_text(openai_client, system_prompt, user_prompt, max_tokens=2200)


def run_batch_2(
    supabase: Client,
    slack_uid: str,
    openai_client: OpenAI,
) -> str:
    """About + Skills + Experience + Featured. Single Opus call, text-only."""
    from audit.audit_prompts import BATCH_2_PROMPT

    hip = build_hip_block(supabase, slack_uid)
    pdf_text = read_data(supabase, slack_uid, "linkedin_pdf_text") or ""
    if len(pdf_text) > 8000:
        pdf_text = pdf_text[:8000] + "\n[...truncated...]"

    system_prompt = "You are Robert California running the 360Brew Audit. Audit four sections back-to-back. Sharp, specific, never sycophantic."
    user_prompt = BATCH_2_PROMPT.format(hip_block=hip, pdf_text=pdf_text)

    return _call_opus_text(openai_client, system_prompt, user_prompt, max_tokens=3500)


def run_batch_3(
    supabase: Client,
    slack_uid: str,
    openai_client: OpenAI,
) -> str:
    """Banner+Top Card + Photo + Activity + Close. Single Opus call, vision."""
    from audit.audit_prompts import BATCH_3_PROMPT
    from vision_helper import list_screenshots

    hip = build_hip_block(supabase, slack_uid)
    pdf_text = read_data(supabase, slack_uid, "linkedin_pdf_text") or ""
    if len(pdf_text) > 4000:
        pdf_text = pdf_text[:4000] + "\n[...truncated...]"

    screenshots = list_screenshots(slack_uid, supabase)
    if not screenshots:
        return (
            "Banner and Top Card\n\nSeverity: high\n\n"
            "I expected screenshots for this section but none are loadable. "
            "Imran, the audit cannot complete the visual sections without the assets. "
            "Re-upload the relevant screenshots and I will retry."
        )

    system_prompt = "You are Robert California running the 360Brew Audit. You have vision. Look at the actual images. No platitudes."
    user_prompt = BATCH_3_PROMPT.format(hip_block=hip, pdf_text=pdf_text)

    return _call_opus_vision(
        openai_client, system_prompt, user_prompt,
        screenshots=screenshots, max_tokens=3500,
    )


# ─── Legacy single-section runners (retained for fallback) ──────────────────
# Not called in normal flow. Available if a batch fails and we want to retry
# specific sections individually.

def run_classification_diagnosis(*args, **kwargs):
    """Legacy. Use run_batch_1 in production."""
    raise NotImplementedError("Replaced by run_batch_1 in 3.5a flow.")


def run_text_section_audit(*args, **kwargs):
    """Legacy. Use run_batch_1 or run_batch_2 in production."""
    raise NotImplementedError("Replaced by run_batch_1/2 in 3.5a flow.")


def run_vision_section_audit(*args, **kwargs):
    """Legacy. Use run_batch_3 in production."""
    raise NotImplementedError("Replaced by run_batch_3 in 3.5a flow.")


def run_audit_close(*args, **kwargs):
    """Legacy. Closing is now embedded inside run_batch_3."""
    raise NotImplementedError("Closing now embedded in run_batch_3.")
