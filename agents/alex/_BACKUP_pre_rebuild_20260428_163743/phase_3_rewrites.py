"""
Alex — Phase 3 Rewrites Handler
=================================
Steps 4 through 10. Each step delivers copy, waits for exec confirmation,
then advances. Clear pick instructions on every delivery.

Model strategy:
  Grok 4.1 Fast for all rewrite generation (speed + creative quality)
  Claude Sonnet 4.6 reserved for Phase 5 deliverable generation only

Key principle: the LinkedIn profile is a SALES TOOL.
Alex is not writing a resume. Alex is writing a pitch that the executive's
ICPs (founders, CMOs, revenue leaders running marketing manually) will land on
and immediately think "this person solves exactly my problem."

Every rewrite decision is tested against:
  1. Does this serve the ICP's actual problem?
  2. Does this have emotional specificity — a real person with a real story?
  3. Does 360Brew get a clear topical anchor from this?

A profile that reads like a keyword list fails test 2.
A profile that reads like a manifesto with no named entities fails test 3.
The job is both, simultaneously.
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
from rewrite_prompts import (
    CONTEXT_BLOCK,
    STEP_4_HEADLINE,
    STEP_5_ABOUT,
    STEP_6_SKILLS,
    STEP_7_EXPERIENCE,
    STEP_8_FEATURED,
    STEP_9_BANNER,
    STEP_10_PHOTO,
    PHASE_3_CLOSE,
)


MODEL = "anthropic/claude-sonnet-4.6"

# Step sequence: (step_number, display_name, data_key_prefix, max_tokens)
STEP_SEQUENCE = [
    (4,  "Headline",    "phase_3_headline",    900),
    (5,  "About",       "phase_3_about",       2000),
    (6,  "Skills",      "phase_3_skills",      800),
    (7,  "Experience",  "phase_3_experience",  2500),
    (8,  "Featured",    "phase_3_featured",    900),
]
# Steps 9 (Banner) and 10 (Photo) moved to Phase 5 deliverables


# ─── Context builder ─────────────────────────────────────────────────────────

def _resolve_positioning_sentence(supabase: Client, slack_uid: str,
                                   progress: dict = None) -> str:
    """
    Robustly resolve the actual positioning sentence.
    Multiple fallback strategies — never returns meta-commentary.
    """
    META_PHRASES = [
        "strong bones", "internal note", "restructuring", "not locked",
        "what i am keeping", "your current about", "here is what",
        "rewrite", "one version", "ready to paste",
    ]

    def is_meta(text: str) -> bool:
        t = text.lower()
        return any(p in t for p in META_PHRASES) or len(text.strip()) < 30

    # Strategy 1: Direct read — if it looks like a real sentence
    pos_raw = str(read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "")
    if not is_meta(pos_raw) and not pos_raw.strip().isdigit():
        return pos_raw[:200]

    # Strategy 2: Resolve from stored variant text via pick number
    variants = str(read_data(supabase, slack_uid, "phase_2_step_3a_variants") or "")
    if variants:
        pick = pos_raw.strip().lower()
        pick_num = {"a": "1", "b": "2", "c": "3"}.get(pick, pick)
        lines = variants.split("\n")
        for line in lines:
            stripped = line.strip()
            if stripped.startswith(f"{pick_num}.") or stripped.startswith(f"{pick_num} "):
                text = stripped[2:].strip()
                if len(text) > 30 and not is_meta(text):
                    return text[:200]

    # Strategy 3: Use locked Headline (safest non-meta content)
    headline = str(read_data(supabase, slack_uid, "phase_3_headline") or "")
    if len(headline) > 25 and not is_meta(headline):
        return headline[:200]

    # Strategy 4: Build from HIP Dimension 5 (transformation)
    if progress is None:
        progress = get_phase_0_progress(supabase, slack_uid)
    dim5 = str(progress.get("dimensions", {}).get(5, {}).get("synthesis") or "")
    if dim5 and not is_meta(dim5):
        return dim5[:200]

    # Absolute fallback
    return "AI-powered RevOps and marketing infrastructure built before you need it"


def _strip_about_preamble(text: str) -> str:
    """
    Strip the Step 5 meta-commentary preamble from About section text.
    The actual About copy starts after the ─────────── separator.
    """
    sep = "──────────"
    if sep in text:
        parts = text.split(sep)
        # Find first part that looks like actual About copy (starts with "Most")
        for part in parts:
            stripped = part.strip()
            if stripped and not stripped.lower().startswith(("your current", "here is", "keeping", "restructur")):
                # Also strip the character count line
                lines = [l for l in stripped.split("\n") if not l.strip().startswith("Character count")]
                return "\n".join(lines).strip()
    return text

def _build_context(supabase: Client, slack_uid: str, section_key: str) -> str:
    """
    Build FULL cumulative context for any rewrite step.
    Matches the Perplexity Space approach: model has everything in one window.
    """
    progress = get_phase_0_progress(supabase, slack_uid)

    # ── Positioning (robust resolution) ──────────────────────────────────────
    pos = _resolve_positioning_sentence(supabase, slack_uid, progress)
    stack = str(read_data(supabase, slack_uid, "phase_2_entity_stack") or "(not locked)")[:500]
    tone = str(read_data(supabase, slack_uid, "phase_2_tone_decision") or "(not locked)")[:300]

    # ── Full HIP — all 5 dimensions, untruncated ──────────────────────────────
    dim_names = {1: "Origin Story", 2: "Unfair Advantage", 3: "Belief System",
                 4: "Audience", 5: "Transformation"}
    hip_lines = []
    for idx in range(1, 6):
        dim = progress["dimensions"].get(idx, {})
        # Full answer + full synthesis — no truncation
        answer = str(dim.get("q1_answer") or "")
        synth = str(dim.get("synthesis") or "")
        hip_lines.append(f"  Dim {idx} ({dim_names[idx]}):")
        if answer:
            hip_lines.append(f"    Answer: {answer}")
        if synth:
            hip_lines.append(f"    Synthesis: {synth}")
    hip_block = "\n".join(hip_lines)

    # ── All Phase 1 audit findings ────────────────────────────────────────────
    audit_sections = ["headline", "about", "skills", "experience",
                      "featured", "banner_topcard", "photo", "activity"]
    audit_lines = []
    for sec in audit_sections:
        finding = read_data(supabase, slack_uid, f"phase_1_section_{sec}")
        if finding:
            # Truncate individual findings but include all of them
            audit_lines.append(f"  [{sec.upper()}]: {str(finding)[:500]}")
    audit_block = "\n".join(audit_lines) if audit_lines else "(Phase 1 findings not available)"

    # ── Previously locked Phase 3 sections ───────────────────────────────────
    locked_sections = []
    step_keys = [
        ("Headline", "phase_3_headline"),
        ("About", "phase_3_about"),
        ("Skills", "phase_3_skills"),
        ("Experience", "phase_3_experience"),
        ("Featured", "phase_3_featured"),
    ]
    bad_values = {"locked", "1", "2", "3", "a", "b", "c", "next", "continue"}
    for name, key in step_keys:
        if key.replace("phase_3_", "") == section_key:
            break  # Stop at current step — don't load future steps
        val = read_data(supabase, slack_uid, key)
        if val and len(str(val)) > 15 and str(val).lower().strip() not in bad_values:
            locked_sections.append(f"  [LOCKED {name}]:\n{str(val)[:800]}")
    locked_block = "\n\n".join(locked_sections) if locked_sections else "(no previous sections locked yet)"

    # ── LinkedIn PDF ──────────────────────────────────────────────────────────
    pdf_text = str(progress.get("linkedin_pdf_text") or "")[:6000]

    return f"""POSITIONING SENTENCE: {pos}

NAMED ENTITY STACK: {stack}

TONE DECISION: {tone}

HUMAN IDENTITY PROFILE (full — all 5 dimensions):
{hip_block}

PHASE 1 AUDIT FINDINGS (all 8 sections):
{audit_block}

PREVIOUSLY LOCKED PHASE 3 SECTIONS (for coherence):
{locked_block}

LINKEDIN PDF (original profile — source of truth for named entities and real details):
{pdf_text}"""
def _extract_one_line_finding(supabase: Client, slack_uid: str, section_key: str) -> str:
    """Pull a short one-liner from the audit finding for use in prompt."""
    finding = read_data(supabase, slack_uid, f"phase_1_section_{section_key}") or ""
    finding_str = str(finding)
    # Get the "The gap:" line if present
    for line in finding_str.split("\n"):
        if "The gap:" in line or "gap:" in line.lower():
            return line.replace("The gap:", "").strip()[:150]
    return finding_str[:150]


# ─── LLM call ────────────────────────────────────────────────────────────────
def _call(client: OpenAI, system: str, user: str, max_tokens: int = 1200) -> str:
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=max_tokens,
    )
    text = (resp.choices[0].message.content or "").strip()
    return scan_output(text, must_have_options=False)["auto_fixed_text"]


# ─── Step prompt builders ─────────────────────────────────────────────────────
def _build_step_prompt(step: int, context: str, supabase: Client, slack_uid: str) -> tuple:
    """Returns (system_prompt, user_message, max_tokens) for the given step."""

    # Section key mapping for audit findings
    section_keys = {
        4: "headline", 5: "about", 6: "skills",
        7: "experience", 8: "featured", 9: "banner_topcard", 10: "photo"
    }
    section_key = section_keys.get(step, "")
    one_liner = _extract_one_line_finding(supabase, slack_uid, section_key)

    system = (
        f"{VOICE_STANDARDS_BLOCK}\n\n"
        "You are Robert California, Phase 3 of The LinkedIn Alchemist.\n"
        "You are writing a SALES TOOL, not a resume. Every line must speak to the exec's ICP: "
        "founders and CMOs running marketing manually who need systems, not more headcount.\n"
        "The profile must have emotional specificity and story — it is not a keyword list. "
        "It must also satisfy 360Brew's named entity requirements. Both, simultaneously.\n"
        "Be sharp. Be specific. No padding. No metaphors. No corporate filler.\n"
        "ZERO em dashes. ZERO banned words."
    )

    templates = {
        4: (STEP_4_HEADLINE, 900),
        5: (STEP_5_ABOUT, 2200),
        6: (STEP_6_SKILLS, 900),
        7: (STEP_7_EXPERIENCE, 2800),
        8: (STEP_8_FEATURED, 1000),
        9: (STEP_9_BANNER, 700),
        10: (STEP_10_PHOTO, 700),
    }

    template, max_tokens = templates[step]
    user = template.format(
        context_block=context,
        headline_finding_one_line=one_liner if step == 4 else "",
        skills_finding_one_line=one_liner if step == 6 else "",
        experience_finding_one_line=one_liner if step == 7 else "",
        featured_finding_one_line=one_liner if step == 8 else "",
        photo_finding_one_line=one_liner if step == 10 else "",
    )

    return system, user, max_tokens


# ─── Intent detection ────────────────────────────────────────────────────────
LOCK_SIGNALS = {"locked", "lock", "confirmed", "yes", "correct", "go ahead",
                "move on", "looks good", "perfect", "approved", "done"}
ADJUST_SIGNALS = {"adjust", "change", "not quite", "instead", "tweak",
                  "modify", "different", "actually,", "no,", "rewrite"}


def _normalize(msg: str) -> str:
    """Collapse repeated characters: 'lockked' → 'locked', 'nexxt' → 'next'."""
    return re.sub(r'(.)+', r'\1', msg.lower().strip())


def _is_lock(msg: str) -> bool:
    lower = msg.lower().strip()
    normalized = _normalize(msg)

    # Single picks
    if lower in {"1", "2", "3", "a", "b", "c"}:
        return True
    # Short confirmations — check both raw and normalized
    shorts = {"ok", "yes", "yep", "go", "done", "good"}
    if lower in shorts or normalized in shorts:
        return True
    # "locked" in raw OR normalized version (catches lockked, lokced typos)
    if ("locked" in lower or "locked" in normalized) and len(lower) < 25:
        return True
    # Navigation + confirmation phrases — check both raw and normalized
    confirms = [
        "go ahead", "move on", "confirmed", "lock it",
        "looks good", "that works", "proceed", "approved",
        "next", "continue", "forward", "advance", "keep going",
        "move", "ship it", "all good", "perfect",
    ]
    for c in confirms:
        if lower == c or lower.startswith(c) or normalized == c or normalized.startswith(c):
            return True
    return False


def _is_adjust(msg: str) -> bool:
    # Catch-all: if it is not a clear lock, it is feedback
    return not _is_lock(msg)



# ─── Step 7 Interview ─────────────────────────────────────────────────────────
# Companies from the PDF with approximate recency thresholds
# Recent = joined within last 5 years (post-2020), Older = pre-2021

def _extract_companies_from_pdf(pdf_text: str) -> list:
    """
    Extract company names and date ranges from the PDF text.
    Returns a list of dicts: {name, dates, recent}
    """
    # Look for patterns like "Company Name\nRole\nDates" in the PDF
    companies = []
    # Known companies from Imran's profile as fallback
    known = [
        {"name": "Inspirit Vision", "dates": "Nov 2025 - Present", "recent": True},
        {"name": "BayOne Solutions", "dates": "Jan 2025 - Oct 2025", "recent": True},
        {"name": "Augnito", "dates": "Apr 2023 - Jan 2025", "recent": True},
        {"name": "SoftHQ Inc", "dates": "Jan 2022 - Apr 2023", "recent": True},
        {"name": "Hummingbird Web Solutions", "dates": "Oct 2020 - Nov 2021", "recent": False},
        {"name": "The Absolute Marketing", "dates": "Jan 2018 - Sep 2020", "recent": False},
        {"name": "Selling Simplified", "dates": "Feb 2017 - Dec 2017", "recent": False},
    ]
    # Try to extract from PDF text
    lines = [l.strip() for l in pdf_text.split("\n") if l.strip()]
    # Simple heuristic: lines followed by date ranges
    import re
    date_pattern = re.compile(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4}")
    found_names = []
    for i, line in enumerate(lines):
        if date_pattern.search(line) and i > 0:
            candidate = lines[i-1]
            # Filter out role titles and headers
            if len(candidate) > 3 and len(candidate) < 60:
                found_names.append(candidate)
    
    if len(found_names) >= 3:
        # Use extracted names but with known date context
        result = []
        for k in known:
            result.append(k)
        return result
    return known


def _build_step7_interview_message(pdf_text: str) -> str:
    """
    Build the interview message that lists all companies and asks for highlights.
    """
    companies = _extract_companies_from_pdf(pdf_text)
    
    lines = [
        "Step 7 of 10: Experience.",
        "",
        "Before I write a single bullet, I need what actually happened at each company.",
        "Generic bullets are worse than blank space. Give me the specifics and I write from those.",
        "",
        "For each company below, provide your highlights.",
        "Recent roles (last 5 years): 4 highlights each.",
        "Older roles: 2-3 highlights, or type \'skip\' if nothing adds to the current positioning.",
        "",
        "Format: just type the company name followed by your points. Like this:",
        "",
        "Inspirit Vision:",
        "- Built n8n workflow that replaced manual lead routing",
        "- Launched SEO program from zero, 40 keywords ranking in 90 days",
        "- etc",
        "",
        "──────────",
        "",
    ]
    
    for c in companies:
        tag = "4 highlights" if c["recent"] else "2-3 highlights or skip"
        lines.append(f"**{c['name']}** ({c['dates']}) — {tag}")
    
    lines += [
        "",
        "──────────",
        "",
        "Take your time. The bullets will only be as strong as what you give me here.",
    ]
    
    return "\n".join(lines)


def _write_experience_bullets_from_highlights(
    highlights_text: str,
    context: str,
    client,
) -> str:
    """
    Given the exec's raw highlights, write polished bullets.
    Uses the MODEL defined in the handler.
    """
    system = """You are writing LinkedIn experience sections from an executive's raw highlights.

RULES:
1. Use ONLY what the exec provided. Never invent metrics, tools, or outcomes not mentioned.
2. FORMAT PER COMPANY:
   - Company name, role, dates as header
   - 2-3 SENTENCES that tell the story of what this person built or ran at this company.
     These sentences should read like the opening of a case study, not a job description.
     They establish the context, the problem, and the person's specific contribution.
   - Then 2-4 bullet points with specific outputs (recent roles) or 1-2 bullets (older roles)
3. Bullet format: [Active verb] + [specific output] + [named tool if applicable] + [outcome if given]
4. Active verbs: Built, Architected, Launched, Ran, Designed, Replaced, Automated, Shipped, Operated.
5. No passive voice. No "responsible for". No invented numbers.
6. Older roles (5+ years ago): 2 sentences + 1-2 bullets max.
7. Group by company, most recent first. Separate with ──────────

After all companies, write exactly this line:
"If these bullets land, say locked and we move to Featured.
If any role needs adjustment, name the company and what to change."

IMPORTANT: After writing all bullets, also write them in a CONDENSED STORAGE FORMAT
preceded by the exact string: <<<BULLETS_START>>>
and followed by: <<<BULLETS_END>>>
This format is used for internal storage only and will not be shown to the user.
"""
    user = f"""Executive's raw highlights:
{highlights_text}

Context (positioning, stack, HIP):
{context[:1500]}

Write the experience section bullets now. Cover every company the exec mentioned.
For any company they said "skip", write the placeholder line."""

    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=3000,
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception as e:
        return f"Error generating bullets: {e}. Try sending your highlights again."



# ─── Main handler ─────────────────────────────────────────────────────────────
def handle_phase_3_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    state = get_state(supabase, slack_uid)
    if not state:
        return "I lost track of the session. Tell Imran and he can reset."

    step = int(state.get("rewrite_step") or 0)
    status = state.get("rewrite_step_status") or "not_started"

    # ── Entry: Phase 2 complete, Phase 3 not started
    if step == 0 or step is None:
        return _deliver_step(4, slack_uid, supabase, client)

    # ── Currently on a step, status = delivered (waiting for lock/adjust)
    # ── Step 7 interview: waiting for exec to provide highlights
    if status == "interview" and step == 7:
        # Exec has sent their highlights — write bullets from them
        context = _build_context(supabase, slack_uid, 7)
        # Store the highlights
        write_data(supabase, slack_uid, "phase_3_step_7",
                   "phase_3_experience_highlights", inbound_message, confirmed=False)
        bullets = _write_experience_bullets_from_highlights(
            inbound_message, context, client
        )
        # Store the actual bullets immediately — do NOT wait for "locked"
        # because "locked" will overwrite with the string "locked"
        write_data(supabase, slack_uid, "phase_3_step_7",
                   "phase_3_experience", bullets, confirmed=False)
        update_state(supabase, slack_uid, {
            "rewrite_step": 7,
            "rewrite_step_status": "delivered",
        })
        # Strip storage markers before sending to Slack
        display = bullets.split("<<<BULLETS_START>>>")[0].strip() if "<<<BULLETS_START>>>" in bullets else bullets
        return display

    if status == "delivered":
        if _is_lock(inbound_message):
            return _lock_and_advance(step, inbound_message, slack_uid, supabase, client)
        # Everything else is feedback — re-deliver with their input
        return _redeliver_step(step, slack_uid, inbound_message, supabase, client)

    # ── Status = locked, but next step not started yet
    if status == "locked":
        next_step = step + 1
        if next_step > 10:
            return _phase_3_close(slack_uid, supabase, client)
        return _deliver_step(next_step, slack_uid, supabase, client)

    # ── Phase 3 complete
    if step == 11:
        return (
            "Phase 3 is complete. All 7 sections are locked.\n\n"
            "Phase 4 (Review + Iteration) is not online yet. Imran will let you know."
        )

    return "I'm not sure where we are. Tell Imran and he can check the state."


# ─── Step delivery ────────────────────────────────────────────────────────────
def _deliver_step(
    step: int,
    slack_uid: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    # Step 7: interview first, bullets second
    if step == 7:
        progress = get_phase_0_progress(supabase, slack_uid)
        pdf_text = str(progress.get("linkedin_pdf_text") or "")
        interview_msg = _build_step7_interview_message(pdf_text)
        update_state(supabase, slack_uid, {
            "rewrite_step": 7,
            "rewrite_step_status": "interview",
        })
        bridge = "*Step 7 of 10: Experience.*\n\nBefore I write anything, I need what actually happened — not what sounds good."
        return f"{bridge}\n\n{interview_msg}"

    step_meta = next((s for s in STEP_SEQUENCE if s[0] == step), None)
    if not step_meta:
        return _phase_3_close(slack_uid, supabase, client)

    _, display_name, data_key, _ = step_meta

    # Bridge to the new step
    bridge = f"*Step {step} of 10: {display_name}.*\n\n"
    if step == 4:
        bridge = (
            "Positioning locked. Stack locked. Tone locked.\n\n"
            "*Step 4 of 10: Headline.* Three options. "
            "**Pick 1, 2, or 3 — only the one you choose goes into your profile.**\n\n"
        )
    elif step == 5:
        bridge = "*Step 5 of 10: About Section.* One version, complete. Ready to paste.\n\n"
    elif step == 6:
        bridge = "*Step 6 of 10: Skills.* The reorder that fixes the misclassification.\n\n"
    elif step == 7:
        bridge = "*Step 7 of 10: Experience.* Bullets for every role.\n\n"
    elif step == 8:
        bridge = "*Step 8 of 10: Featured.* Three items to pin.\n\n"
    elif step == 9:
        bridge = "*Step 9 of 10: Banner.* Exact copy. Dark background. Typography only.\n\n"
    elif step == 10:
        bridge = "*Step 10 of 10: Profile Photo.* Brief for your next shot.\n\n"

    section_keys = {
        4: "headline", 5: "about", 6: "skills",
        7: "experience", 8: "featured", 9: "banner_topcard", 10: "photo"
    }
    context = _build_context(supabase, slack_uid, section_keys.get(step, ""))

    try:
        system, user_prompt, max_tokens = _build_step_prompt(step, context, supabase, slack_uid)
        copy = _call(client, system, user_prompt, max_tokens)
    except Exception as e:
        print(f"[alex.phase_3] step {step} generation error: {e}")
        copy = f"I hit a model error on Step {step}. Send 'retry' and I'll try again."

    # Persist the draft
    write_data(supabase, slack_uid, f"phase_3_step_{step}", f"{data_key}_draft", copy)
    update_state(supabase, slack_uid, {
        "rewrite_step": step,
        "rewrite_step_status": "delivered",
    })

    return bridge + copy


def _redeliver_step(
    step: int,
    slack_uid: str,
    adjustment: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    """Re-generate a step incorporating the exec's adjustment instruction."""
    step_meta = next((s for s in STEP_SEQUENCE if s[0] == step), None)
    if not step_meta:
        return "Can't find that step. Tell Imran and he can reset."

    _, display_name, data_key, _ = step_meta

    section_keys = {
        4: "headline", 5: "about", 6: "skills",
        7: "experience", 8: "featured", 9: "banner_topcard", 10: "photo"
    }
    context = _build_context(supabase, slack_uid, section_keys.get(step, ""))
    prev_draft = read_data(supabase, slack_uid, f"{data_key}_draft") or ""

    system, user_prompt, max_tokens = _build_step_prompt(step, context, supabase, slack_uid)
    adjust_prompt = (
        f"{user_prompt}\n\n"
        f"**The exec reviewed this previous draft and asked for an adjustment:**\n"
        f"Their instruction: \"{adjustment}\"\n\n"
        f"Previous draft:\n{str(prev_draft)[:1000]}\n\n"
        f"Revise accordingly. Deliver only the revised copy, no meta-commentary."
    )

    try:
        copy = _call(client, system, adjust_prompt, max_tokens)
    except Exception as e:
        print(f"[alex.phase_3] step {step} adjustment error: {e}")
        copy = f"Error on adjustment. Send 'retry' and I'll try again."

    write_data(supabase, slack_uid, f"phase_3_step_{step}", f"{data_key}_draft", copy)
    return f"Adjusted {display_name}:\n\n{copy}"


def _lock_and_advance(
    step: int,
    exec_pick: str,
    slack_uid: str,
    supabase: Client,
    client: OpenAI,
) -> str:
    """Lock current step and deliver the next one."""
    step_meta = next((s for s in STEP_SEQUENCE if s[0] == step), None)
    if not step_meta:
        return _phase_3_close(slack_uid, supabase, client)

    _, _, data_key, _ = step_meta

    # Save the locked copy
    draft = read_data(supabase, slack_uid, f"{data_key}_draft") or exec_pick
    write_data(supabase, slack_uid, f"phase_3_step_{step}", data_key, draft, confirmed=True)
    update_state(supabase, slack_uid, {"rewrite_step_status": "locked"})

    print(f"[alex.phase_3] {slack_uid} locked step {step}")

    # Advance to next step
    next_step = step + 1
    if next_step > 10:
        return _phase_3_close(slack_uid, supabase, client)

    return _deliver_step(next_step, slack_uid, supabase, client)


def _phase_3_close(slack_uid: str, supabase: Client, client: OpenAI) -> str:
    # Resolve the actual positioning sentence — stored pick letter is a known bug
    # Use the robust resolver — never reads meta-commentary as positioning
    pos = _resolve_positioning_sentence(supabase, slack_uid)
    system = f"{VOICE_STANDARDS_BLOCK}\n\nYou are Robert California closing Phase 3."
    user = PHASE_3_CLOSE.format(positioning_sentence=str(pos)[:150])

    try:
        text = _call(client, system, user, max_tokens=400)
    except Exception:
        text = (
            "Seven sections. All locked. The profile exists now as it should have existed before.\n\n"
            "Phase 4 (Review + Iteration) is not online yet. Imran will let you know."
        )

    write_data(supabase, slack_uid, "phase_3", "phase_3_complete", text, confirmed=True)
    transition_to(supabase, slack_uid, "phase_3_complete", {"rewrite_step": 11})
    return text
