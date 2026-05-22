"""
Alex — Welcome Cascade + Asset Collection Handler
==================================================
Two responsibilities:

1. Run the welcome message cascade on first contact, paced 2.5s apart.
2. Once welcome is done, handle the asset collection turn (PDF + URL + screenshots).

The welcome cascade is special: it returns a LIST of messages, not a single
string. The router knows to send each one with a delay between them.

Asset collection is conversational. The exec might upload PDF first, URL later,
screenshots in any order. We track receipt of each and only transition to
Phase 0 when all three categories are satisfied.
"""

import os
from typing import Dict, List, Optional, Tuple

from openai import OpenAI
from supabase import Client

from prompt_assembler import assemble_system_prompt
from phase_state import get_state, update_state, transition_to
from session_data import write_data, read_data, get_phase_0_progress
from question_validator import scan_output


# Imported lazily to avoid circular imports
def _get_welcome_messages():
    from welcome_sequence import (
        WELCOME_MESSAGES,
        WELCOME_MESSAGE_DELAY_SECONDS,
        MIN_SCREENSHOTS_REQUIRED,
    )
    return WELCOME_MESSAGES, WELCOME_MESSAGE_DELAY_SECONDS, MIN_SCREENSHOTS_REQUIRED


def get_welcome_cascade(slack_uid: str, supabase: Client) -> List[str]:
    """
    Returns the list of welcome messages to send. Marks state so we don't
    re-run the cascade.
    """
    messages, _, _ = _get_welcome_messages()

    # Mark welcome sent and transition to awaiting_assets
    update_state(supabase, slack_uid, {
        "welcome_sent": True,
        "current_phase": "awaiting_assets",
        "awaiting_pdf_upload": True,
    })

    return list(messages)


def get_welcome_delay_seconds() -> float:
    _, delay, _ = _get_welcome_messages()
    return float(delay)


def _count_screenshots(supabase: Client, slack_uid: str) -> int:
    """Count screenshots already uploaded for this exec."""
    try:
        res = (
            supabase.table("alchemist_assets")
            .select("id", count="exact")
            .eq("slack_uid", slack_uid)
            .eq("asset_type", "screenshot")
            .execute()
        )
        return res.count or 0
    except Exception as e:
        print(f"[alex.welcome_cascade] _count_screenshots error: {e}")
        return 0


# ─── Asset collection turn ──────────────────────────────────────────────────
def handle_assets_turn(
    slack_uid: str,
    inbound_message: str,
    asset_summary: Dict,
    supabase: Client,
    openai_client: OpenAI,
) -> Tuple[str, bool]:
    """
    Handle a turn during the awaiting_assets phase.

    asset_summary is the dict returned by asset_handler.ingest_files() for THIS turn:
      - pdf_received (bool)
      - screenshot_count (int) — number uploaded in this turn only
      - extracted_text, extracted_name (PDF parsing results)

    Returns (response_text, should_start_phase_0).
    """
    state = get_state(supabase, slack_uid)
    if not state:
        return ("Something's wrong on my side. Hold a moment.", False)

    _, _, MIN_SCREENSHOTS = _get_welcome_messages()

    # 1. PDF was uploaded this turn? Persist the extracted text.
    if asset_summary.get("pdf_received"):
        text = asset_summary.get("extracted_text")
        if text:
            write_data(supabase, slack_uid, "awaiting_assets", "linkedin_pdf_text", text, confirmed=True)
            try:
                supabase.table("exec_profiles").update({
                    "linkedin_pdf_uploaded": True,
                    "linkedin_pdf_text": text[:50000],
                }).eq("slack_uid", slack_uid).execute()
            except Exception as e:
                print(f"[alex.welcome_cascade] exec_profiles update error: {e}")

        name = asset_summary.get("extracted_name")
        if name:
            write_data(supabase, slack_uid, "awaiting_assets", "exec_full_name", name, confirmed=True)
            try:
                supabase.table("exec_profiles").update({"exec_full_name": name}).eq("slack_uid", slack_uid).execute()
            except Exception:
                pass

    # 2. Screenshots uploaded this turn? Update the running count.
    if asset_summary.get("screenshot_count"):
        try:
            total = _count_screenshots(supabase, slack_uid)
            supabase.table("exec_profiles").update({
                "linkedin_screenshots_uploaded": total
            }).eq("slack_uid", slack_uid).execute()
        except Exception as e:
            print(f"[alex.welcome_cascade] screenshot count update error: {e}")

    # 3. Check the message for a LinkedIn URL.
    from asset_handler import extract_linkedin_url
    url = extract_linkedin_url(inbound_message)
    if url:
        write_data(supabase, slack_uid, "awaiting_assets", "linkedin_profile_url", url, confirmed=True)
        try:
            supabase.table("exec_profiles").update({"linkedin_profile_url": url}).eq("slack_uid", slack_uid).execute()
        except Exception as e:
            print(f"[alex.welcome_cascade] URL update error: {e}")

    # 4. Check what's now on file.
    pdf_text = read_data(supabase, slack_uid, "linkedin_pdf_text")
    url_on_file = read_data(supabase, slack_uid, "linkedin_profile_url")
    screenshot_count = _count_screenshots(supabase, slack_uid)

    have_pdf = bool(pdf_text)
    have_url = bool(url_on_file)
    have_enough_screenshots = screenshot_count >= MIN_SCREENSHOTS

    # ── All three categories satisfied → advance to Phase 0
    if have_pdf and have_url and have_enough_screenshots:
        update_state(supabase, slack_uid, {
            "current_phase": "phase_0_dim_1",
            "phase_0_dimension": 1,
            "phase_0_question_in_dimension": 0,
            "awaiting_pdf_upload": False,
            "persona_active": "robert_california",
        })
        return (_acknowledge_assets_received(slack_uid, openai_client, supabase), True)  # gate cleared

    # ── Otherwise, generate a status nudge based on what's still missing
    return (
        _generate_assets_status_nudge(
            have_pdf=have_pdf,
            have_url=have_url,
            screenshot_count=screenshot_count,
            min_required=MIN_SCREENSHOTS,
            inbound_message=inbound_message,
        ),
        False,
    )


def _generate_assets_status_nudge(
    have_pdf: bool,
    have_url: bool,
    screenshot_count: int,
    min_required: int,
    inbound_message: str,
) -> str:
    """
    Produce a deterministic, friendly status update based on what's still missing.
    Doesn't call the LLM, this is pure string construction. Faster, cheaper, and
    avoids any chance of the model going off-script during asset collection.
    """
    have_lines = []
    need_lines = []

    if have_pdf:
        have_lines.append(":white_check_mark: LinkedIn PDF")
    else:
        need_lines.append("the LinkedIn PDF (Profile, More, Save to PDF, drag into this DM)")

    if have_url:
        have_lines.append(":white_check_mark: LinkedIn URL")
    else:
        need_lines.append("your LinkedIn URL (paste it in the chat)")

    if screenshot_count >= min_required:
        have_lines.append(f":white_check_mark: {screenshot_count} screenshots")
    else:
        remaining = min_required - screenshot_count
        if screenshot_count == 0:
            need_lines.append(
                f"at least {min_required} screenshots (banner+top card, About, "
                "Featured, Experience, Skills)"
            )
        else:
            need_lines.append(
                f"{remaining} more screenshot{'s' if remaining != 1 else ''} "
                f"(you've sent {screenshot_count} so far)"
            )

    out_parts = []

    if have_lines:
        out_parts.append("Got these so far:\n" + "\n".join(have_lines))

    if need_lines:
        out_parts.append("Still need:\n• " + "\n• ".join(need_lines))

    out_parts.append("Take your time.")

    return "\n\n".join(out_parts)


def _acknowledge_assets_received(slack_uid: str, openai_client: OpenAI, supabase: Client) -> str:
    """
    Short Robert California acknowledgement after all assets are on file.
    Tells the exec we're reading the profile and Phase 0 begins next turn.
    """
    progress = get_phase_0_progress(supabase, slack_uid)
    pdf = progress.get("linkedin_pdf_text") or ""
    pdf_excerpt = pdf[:1500]

    system_prompt = f"""You are Robert California. The executive has just uploaded their LinkedIn PDF, shared their URL, and sent screenshots of their key profile sections.

You have their PDF in front of you. Excerpt:
```
{{pdf_excerpt}}
```

Write a brief acknowledgement, 2-3 sentences. Robert California voice. Do NOT ask a question yet, just acknowledge that you have what you need, that you've started reading the profile and screenshots, and that the first question is coming next.

DO NOT use em dashes. Use clean Markdown. Output goes to Slack."""
    system_prompt = system_prompt.replace("{pdf_excerpt}", pdf_excerpt)

    user_message = "Acknowledge now."

    resp = openai_client.chat.completions.create(
        model="anthropic/claude-sonnet-4.6",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        max_tokens=400,
    )
    text = resp.choices[0].message.content.strip()
    return scan_output(text, must_have_options=False)["auto_fixed_text"]
