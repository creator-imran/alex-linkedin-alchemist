"""
Alex — Phase 5: Deliverables
==============================
Triggers on user typing 'phase 5', 'deliverables', or 'session report'.
Generates 4 separate downloadable files:
  1. Session Report (HTML) — full transformation summary
  2. 90-Day Content Plan (HTML) — pillar architecture from 08_90_day_cluster_plan.md
  3. Banner Image (PNG) — generated via Nano Banana 3 (Gemini 3 Pro Image Preview)
  4. Photo Guidance Brief (HTML) — direction for next profile photo

All files written to a per-user storage path. Slack file uploads handle delivery.
"""

import os
import sys
import re
import base64
import json
import datetime
from pathlib import Path
from typing import Optional, Tuple, List

import requests
from openai import OpenAI
from supabase import Client

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ALCH_DIR = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _ALCH_DIR)

from phase_state import get_state, update_state, transition_to
from session_data import write_data, read_data, get_phase_0_progress

TEXT_MODEL = "anthropic/claude-sonnet-4.6"
IMAGE_MODEL = "google/gemini-3-pro-image-preview"

OPENROUTER_BASE = "https://openrouter.ai/api/v1"


# ─── Storage path setup ──────────────────────────────────────────────────────
def _output_dir(slack_uid: str) -> Path:
    """Where Phase 5 deliverables get written for this exec."""
    base = Path.home() / "my_marketing_team" / "storage" / "alex" / slack_uid / "phase_5"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _timestamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


# ─── Context loaders ─────────────────────────────────────────────────────────
def _load_full_session_data(supabase: Client, slack_uid: str) -> dict:
    """Pull everything the exec produced across Phases 0-4 into one dict."""
    progress = get_phase_0_progress(supabase, slack_uid)

    # HIP synthesis per dimension
    dim_names = {1: "Origin Story", 2: "Unfair Advantage", 3: "Belief System",
                 4: "Audience", 5: "Transformation"}
    hip = {}
    for idx in range(1, 6):
        dim = progress["dimensions"].get(idx, {})
        hip[idx] = {
            "name": dim_names[idx],
            "answer": str(dim.get("q1_answer") or ""),
            "synthesis": str(dim.get("synthesis") or ""),
        }

    # Phase 1 audit findings
    audit = {}
    for sec in ["headline", "about", "skills", "experience", "featured",
                "banner_topcard", "photo", "activity"]:
        audit[sec] = str(read_data(supabase, slack_uid, f"phase_1_section_{sec}") or "")

    # Phase 2 decisions
    positioning = str(read_data(supabase, slack_uid, "phase_2_positioning_sentence") or "")
    entity_stack = str(read_data(supabase, slack_uid, "phase_2_entity_stack") or "")
    tone = str(read_data(supabase, slack_uid, "phase_2_tone_decision") or "")

    # Phase 3 locked sections
    p3 = {
        "headline": str(read_data(supabase, slack_uid, "phase_3_headline") or ""),
        "about": str(read_data(supabase, slack_uid, "phase_3_about") or ""),
        "skills": str(read_data(supabase, slack_uid, "phase_3_skills") or ""),
        "experience": str(read_data(supabase, slack_uid, "phase_3_experience") or ""),
        "featured": str(read_data(supabase, slack_uid, "phase_3_featured") or ""),
    }

    # Phase 4 scoring
    p4 = str(read_data(supabase, slack_uid, "phase_4_scoring_output") or "")

    return {
        "exec_name": re.sub(r'(?i)^contact\s+', '', progress.get("exec_full_name") or "").strip() or "Executive",
        "linkedin_url": progress.get("linkedin_url") or "",
        "hip": hip,
        "audit": audit,
        "positioning": positioning,
        "entity_stack": entity_stack,
        "tone": tone,
        "p3": p3,
        "p4_scoring": p4,
    }


# ─── HTML helpers ────────────────────────────────────────────────────────────
HTML_BASE_CSS = """
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif;
    background: #0a0a0a;
    color: #e8e8e8;
    line-height: 1.65;
    padding: 60px 40px;
  }
  .container { max-width: 880px; margin: 0 auto; }
  h1 {
    font-size: 36px;
    font-weight: 700;
    color: #ffffff;
    margin-bottom: 8px;
    letter-spacing: -0.02em;
  }
  h2 {
    font-size: 22px;
    font-weight: 600;
    color: #ffffff;
    margin-top: 48px;
    margin-bottom: 16px;
    padding-bottom: 8px;
    border-bottom: 1px solid #2a2a2a;
    letter-spacing: -0.01em;
  }
  h3 {
    font-size: 17px;
    font-weight: 600;
    color: #d0d0d0;
    margin-top: 28px;
    margin-bottom: 10px;
  }
  p { margin-bottom: 14px; color: #b8b8b8; }
  .muted { color: #888888; font-size: 14px; }
  .hero {
    border-bottom: 1px solid #2a2a2a;
    padding-bottom: 32px;
    margin-bottom: 0;
  }
  .meta {
    display: flex;
    gap: 24px;
    font-size: 13px;
    color: #666666;
    margin-top: 12px;
  }
  .copy-block {
    background: #141414;
    border: 1px solid #2a2a2a;
    border-radius: 8px;
    padding: 24px;
    margin: 16px 0;
    font-family: "JetBrains Mono", "SF Mono", Menlo, monospace;
    font-size: 14px;
    color: #e0e0e0;
    white-space: pre-wrap;
    line-height: 1.6;
  }
  .quote-block {
    border-left: 3px solid #4a9eff;
    padding: 12px 0 12px 20px;
    margin: 16px 0;
    color: #d0d0d0;
    font-style: italic;
  }
  .score-row {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 0;
    border-bottom: 1px solid #1a1a1a;
  }
  .score-name { flex: 1; font-weight: 500; color: #e0e0e0; }
  .score-value {
    font-weight: 700;
    font-size: 18px;
    color: #4a9eff;
    min-width: 60px;
  }
  .score-bar {
    flex: 2;
    height: 4px;
    background: #1a1a1a;
    border-radius: 2px;
    overflow: hidden;
  }
  .score-bar-fill {
    height: 100%;
    background: linear-gradient(90deg, #4a9eff 0%, #6ab0ff 100%);
  }
  .label {
    display: inline-block;
    background: #1a1a1a;
    color: #888888;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    padding: 4px 10px;
    border-radius: 4px;
    margin-right: 8px;
  }
  .stack-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
    gap: 8px;
    margin: 16px 0;
  }
  .stack-item {
    background: #141414;
    border: 1px solid #2a2a2a;
    border-radius: 6px;
    padding: 10px 14px;
    text-align: center;
    color: #d0d0d0;
    font-size: 14px;
    font-weight: 500;
  }
  .action-card {
    background: #141414;
    border: 1px solid #2a2a2a;
    border-left: 3px solid #4a9eff;
    border-radius: 6px;
    padding: 18px 20px;
    margin: 12px 0;
  }
  .action-card .action-title {
    font-weight: 600;
    color: #ffffff;
    margin-bottom: 6px;
  }
  footer {
    margin-top: 80px;
    padding-top: 24px;
    border-top: 1px solid #2a2a2a;
    color: #555555;
    font-size: 12px;
  }
</style>
"""


def _html_doc(title: str, body: str, extra_css: str = '') -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  {HTML_BASE_CSS}
</head>
<body>
  <div class="container">
    {body}
  </div>
</body>
</html>"""


def _esc(text: str) -> str:
    """HTML escape user-provided text."""
    if not text:
        return ""
    return (str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))


# ─── Deliverable 1: Session Report ───────────────────────────────────────────
def _build_session_report(data: dict) -> str:
    name = _esc(data["exec_name"])
    today = datetime.datetime.now().strftime("%B %d, %Y")

    # HIP section
    hip_html = ""
    for idx in range(1, 6):
        d = data["hip"].get(idx, {})
        if d.get("synthesis"):
            hip_html += f"""
            <h3>Dimension {idx}: {_esc(d['name'])}</h3>
            <div class="quote-block">{_esc(d['synthesis'])}</div>"""

    # Phase 3 sections
    p3_html = f"""
    <h2>Headline</h2>
    <div class="copy-block">{_esc(data['p3']['headline'])}</div>

    <h2>About Section</h2>
    <div class="copy-block">{_esc(data['p3']['about'])}</div>

    <h2>Skills</h2>
    <div class="copy-block">{_esc(data['p3']['skills'])}</div>

    <h2>Experience</h2>
    <div class="copy-block">{_esc(data['p3']['experience'])}</div>

    <h2>Featured</h2>
    <div class="copy-block">{_esc(data['p3']['featured'])}</div>
    """

    # Phase 4 scoring
    p4_html = f"""
    <h2>360Brew Scoring + Action Items</h2>
    <div class="copy-block">{_esc(data['p4_scoring'])}</div>
    """

    body = f"""
    <div class="hero">
      <h1>The LinkedIn Alchemist</h1>
      <p class="muted">Session Report for {name}</p>
      <div class="meta">
        <span>Generated {today}</span>
        <span>·</span>
        <span>Powered by Claude Sonnet 4.6 + 360Brew analysis</span>
      </div>
    </div>

    <h2>Positioning Sentence</h2>
    <div class="quote-block">{_esc(data['positioning'])}</div>

    <h2>Tone</h2>
    <p>{_esc(data['tone'])}</p>

    <h2>Named Entity Stack</h2>
    <div class="copy-block">{_esc(data['entity_stack'])}</div>

    <h2>Human Identity Profile</h2>
    {hip_html}

    <h2>Profile Rewrites</h2>
    {p3_html}

    {p4_html}

    <footer>
      Generated by Alex — The LinkedIn Alchemist · Inspirit Vision
    </footer>
    """
    return _html_doc(f"Session Report — {name}", body)


# ─── Deliverable 2: 90-Day Content Plan ──────────────────────────────────────
def _generate_content_plan(data: dict, client: OpenAI) -> str:
    """Use Sonnet to generate a 90-day content plan based on the HIP."""
    system = """You are generating a 90-day LinkedIn content plan for an executive
who has completed The LinkedIn Alchemist. The plan follows a 3-pillar architecture:

  Pillar 1 — Proof of Work (40%): Posts that show specific systems built, tools used,
    real outcomes. Each post pins a named entity from the Primary Stack.
  Pillar 2 — Belief / Worldview (30%): Posts that argue the contrarian thesis from
    HIP Dimension 3. Long-form preferred.
  Pillar 3 — Pattern Recognition (30%): Posts that name what others miss. Industry
    observations grounded in the exec's specific work.

OUTPUT REQUIREMENTS:
- Generate 12 posts total (one per week × 12 weeks). 
- Distribute across pillars: 5 Proof / 4 Belief / 3 Pattern.
- For each post:
    Week N — [Pillar Tag]
    Title (paste-ready, under 200 chars)
    Hook line (the first sentence that earns dwell)
    Format: post / article / carousel / document
    Why it earns the slot: one sentence naming the 360Brew mechanism
    Named entities to include: comma-separated list

Output as plain HTML using <h3>, <p>, <ul>, <li>, <strong> tags. No emojis.
NO em dashes. NO banned words: additionally, crucial, transformative, pivotal."""

    user = f"""Executive HIP, positioning, and stack:

POSITIONING SENTENCE:
{data['positioning']}

PRIMARY ENTITY STACK:
{data['entity_stack']}

TONE: {data['tone']}

HIP Dimension 3 (Belief): {data['hip'].get(3, {}).get('synthesis', '')}
HIP Dimension 4 (Audience): {data['hip'].get(4, {}).get('synthesis', '')}
HIP Dimension 5 (Transformation): {data['hip'].get(5, {}).get('synthesis', '')}

Generate the 12-week content plan now. Plain HTML output — no surrounding boilerplate."""

    resp = client.chat.completions.create(
        model=TEXT_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=4000,
    )
    plan_html = (resp.choices[0].message.content or "").strip()

    # Strip code-fence wrappers if model added them
    plan_html = re.sub(r"^```html\s*", "", plan_html)
    plan_html = re.sub(r"\s*```\s*$", "", plan_html)

    name = _esc(data["exec_name"])
    today = datetime.datetime.now().strftime("%B %d, %Y")

    body = f"""
    <div class="hero">
      <h1>90-Day Content Launch Plan</h1>
      <p class="muted">Twelve posts. Three pillars. Built for {name}.</p>
      <div class="meta">
        <span>Generated {today}</span>
        <span>·</span>
        <span>Aligned to your locked positioning sentence</span>
      </div>
    </div>

    <h2>Three-Pillar Architecture</h2>
    <p><strong>Pillar 1 — Proof of Work (40%):</strong> Five posts that show systems you have built, named tools deployed, real outcomes. Each one pins a Primary Stack entity for 360Brew classification.</p>
    <p><strong>Pillar 2 — Belief / Worldview (30%):</strong> Four posts that argue your contrarian thesis. Long-form. These earn the saves and the follows.</p>
    <p><strong>Pillar 3 — Pattern Recognition (30%):</strong> Three posts that name what others in the category miss. Industry observation grounded in your work.</p>

    <h2>The Twelve Weeks</h2>
    {plan_html}

    <footer>
      Generated by Alex — The LinkedIn Alchemist · Inspirit Vision
    </footer>
    """
    return _html_doc(f"90-Day Content Plan — {name}", body)


# ─── Deliverable 3: Banner Image (Nano Banana 3) ─────────────────────────────

def _build_profile_copy(data: dict) -> str:
    """
    Clean copy-paste ready HTML document containing all 5 rewritten LinkedIn sections.
    No LLM call — deterministic from Phase 3 locked data.
    The exec opens this file and copies each section directly into LinkedIn.
    """
    name = _esc(data["exec_name"])
    today = __import__('datetime').datetime.now().strftime("%B %d, %Y")
    p3 = data.get("p3", {})

    skills_raw = p3.get("skills", "")
    # Format skills as a clean numbered list if it's a block of text
    skills_lines = [l.strip().lstrip("0123456789.-•*").strip()
                    for l in skills_raw.split("\n") if l.strip()
                    and not l.strip().lower().startswith("top 3")
                    and not l.strip().lower().startswith("position")]
    skills_html = "\n".join(
        f'<li>{_esc(s)}</li>' for s in skills_lines if s
    )

    body = f"""
    <div class="hero">
      <h1>LinkedIn Profile Copy</h1>
      <p class="muted">Copy-paste ready. Each section is formatted for direct LinkedIn input.</p>
      <div class="meta">
        <span>Generated {today}</span>
        <span>·</span>
        <span>For {name}</span>
      </div>
    </div>

    <div class="instructions">
      <p>How to use this document: open LinkedIn, click Edit on each section,
      paste the content below. The sections are in the order LinkedIn shows them.</p>
    </div>

    <h2>① Headline</h2>
    <p class="section-note">Settings → Edit intro → Headline field (max 220 chars)</p>
    <div class="copy-block selectable">{_esc(p3.get("headline", ""))}</div>

    <h2>② About</h2>
    <p class="section-note">Profile → Edit → About section (max 2,600 chars)</p>
    <div class="copy-block selectable">{_esc(p3.get("about", ""))}</div>

    <h2>③ Skills</h2>
    <p class="section-note">Profile → Add profile section → Skills → reorder top 3</p>
    <ol class="skill-list">
      {skills_html}
    </ol>

    <h2>④ Experience</h2>
    <p class="section-note">Profile → edit each role → add description bullets</p>
    <div class="copy-block selectable">{_esc(p3.get("experience", ""))}</div>

    <h2>⑤ Featured</h2>
    <p class="section-note">Profile → Add profile section → Featured → add each item</p>
    <div class="copy-block selectable">{_esc(p3.get("featured", ""))}</div>
"""

    extra_css = """
    .instructions {
      background: #141414;
      border: 1px solid #2a2a2a;
      border-left: 3px solid #4a9eff;
      border-radius: 6px;
      padding: 14px 18px;
      margin: 24px 0;
      color: #888888;
      font-size: 13px;
    }
    .section-note {
      font-size: 12px;
      color: #555555;
      margin: 4px 0 10px;
      font-style: italic;
    }
    .selectable { user-select: all; cursor: text; }
    .skill-list {
      padding-left: 24px;
      margin: 16px 0;
      color: #b8b8b8;
    }
    .skill-list li { padding: 4px 0; }
    """

    return _html_doc(f"LinkedIn Profile Copy — {name}", body, extra_css)


def _generate_banner_image(data: dict) -> Tuple[Optional[bytes], str]:
    """
    Generate a 1584x396 LinkedIn banner using Nano Banana 3.
    Returns (image_bytes, prompt_used). image_bytes is None on failure.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None, "No OPENROUTER_API_KEY in environment"

    # Build a focused image prompt
    pos = data['positioning'][:200] if data['positioning'] else ""

    # Derive Line 1 and Line 2 from the LOCKED HEADLINE (clause 1 and last clause)
    # Reason: data['entity_stack'] from Phase 2 includes career breadth (past employers)
    # which doesn't belong on a forward-looking banner. The headline's clauses are the
    # curated public-facing positioning the exec chose.
    headline_text = ""
    _p3 = data.get("p3", {})
    if isinstance(_p3, dict):
        headline_text = str(_p3.get("headline", "") or "")

    # Look up actual variant text if headline stored only the pick character ('1'/'2'/'3')
    if headline_text and len(headline_text.strip()) <= 3:
        _pick = headline_text.strip()
        _raw = ""
        for _k in ["phase_3_step_4_raw_output", "phase_3_headline_variants",
                   "phase_3_step_1_raw_output"]:
            _raw = data.get(_k, "")
            if not _raw:
                # Try reading from session_data directly if available in data dict
                _raw = str(data.get("_session", {}).get(_k, ""))
            if _raw and len(_raw) > 100:
                break
        if _raw:
            _vm = re.search(rf"Variant\s+{re.escape(_pick)}[^\w]([\s\S]*?)(?=\n\s*Variant\s+\d|\Z)",
                            _raw, re.IGNORECASE)
            if _vm:
                headline_text = _vm.group(1).strip()
                headline_text = re.sub(r"^[\s:>\*\-\u2014\u2013\"\']+", "", headline_text).strip()

    # Split into clauses by |
    _clauses = [_c.strip() for _c in headline_text.split("|") if _c.strip()]

    def _clean_clause(_s):
        return re.sub(r"^[\*\>\"\'\s]+|[\*\>\"\'\s]+$", "", _s).strip()

    # Line 2 from last clause (curated entities)
    entities = []
    if _clauses:
        _last = _clean_clause(_clauses[-1])
        # If last clause has · separators, treat as entity list
        if "·" in _last or "•" in _last:
            entities = [_e.strip() for _e in re.split(r"[·•]", _last) if _e.strip()][:5]

    line_2 = " · ".join(entities) if entities else "AI Systems · RevOps · Workflow Architecture"

    # Line 1 from clause 1 of the headline we already resolved above
    _line_1_raw = _clean_clause(_clauses[0]) if _clauses else ""
    if _line_1_raw and len(_line_1_raw) > 8:
        line_1 = _line_1_raw
        if len(line_1) > 65:
            line_1 = line_1[:65].rsplit(" ", 1)[0].rstrip(".,;:")
    else:
        line_1 = "Marketing built as infrastructure"

    image_prompt = (
        "Generate a professional LinkedIn banner image, exactly 1584x396 pixels "
        "(4:1 aspect ratio).\n\n"
        "STRICT REQUIREMENTS:\n"
        "1. Background: solid #0A0A0A (near-black). Nothing else. No gradient, no texture.\n"
        "2. Typography only. No icons, no logos, no photos, no illustrations, "
        "no abstract shapes, no decorative elements.\n"
        "3. Two lines of text positioned in the LEFT 60% of the canvas, vertically centered. "
        "Right 40% must be completely empty (solid #0A0A0A).\n\n"
        "TEXT TO RENDER (render these exact strings, no other text anywhere):\n\n"
        f"PRIMARY LINE — large bold WHITE text, 38pt sans-serif (Inter or similar):\n"
        f"{line_1}\n\n"
        f"SECONDARY LINE — smaller medium-gray text (#888888), 16pt sans-serif, "
        f"positioned 24px below the primary line:\n"
        f"{line_2}\n\n"
        "DO NOT add any other text. DO NOT add the words 'Primary', 'Secondary', "
        "'Stack', 'Banner', 'Line 1', 'Line 2', or any label descriptors. "
        "DO NOT add subtitles, taglines, captions, or watermarks not specified above.\n\n"
        "Aesthetic: minimalist, executive-grade, similar to a Stripe or Linear "
        "marketing header. Text must be crisp, sharp, no anti-aliasing artifacts. "
        "Every character must be cleanly rendered and readable.\n\n"
        "Output: 1584x396 PNG. The image contains ONLY the solid dark background "
        "and the two specified lines of text. Nothing else exists in the image."
    )

    try:
        resp = requests.post(
            f"{OPENROUTER_BASE}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://inspiritvision.com",
                "X-Title": "Alex - LinkedIn Alchemist",
            },
            json={
                "model": IMAGE_MODEL,
                "messages": [{"role": "user", "content": image_prompt}],
                "modalities": ["image", "text"],
            },
            timeout=120,
        )
        resp.raise_for_status()
        result = resp.json()

        # Extract image from response — Nano Banana returns base64 in message content
        message = result.get("choices", [{}])[0].get("message", {})

        # Try multiple response formats
        # Format 1: images array on the message
        images = message.get("images") or []
        if images:
            for img in images:
                if isinstance(img, dict):
                    url = (img.get("image_url", {}) or {}).get("url") or img.get("url")
                    if url and url.startswith("data:image"):
                        b64 = url.split(",", 1)[1]
                        return base64.b64decode(b64), image_prompt

        # Format 2: content as list of parts
        content = message.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    if part.get("type") == "image_url":
                        url = (part.get("image_url", {}) or {}).get("url", "")
                        if url.startswith("data:image"):
                            b64 = url.split(",", 1)[1]
                            return base64.b64decode(b64), image_prompt

        return None, f"No image in response. Raw keys: {list(message.keys())}"

    except requests.exceptions.HTTPError as e:
        return None, f"HTTP {e.response.status_code}: {e.response.text[:300]}"
    except Exception as e:
        return None, f"Error: {type(e).__name__}: {str(e)[:300]}"


# ─── Deliverable 4: Photo Guidance ───────────────────────────────────────────
def _build_photo_guidance(data: dict) -> str:
    name = _esc(data["exec_name"])
    today = datetime.datetime.now().strftime("%B %d, %Y")

    body = f"""
    <div class="hero">
      <h1>Profile Photo Direction</h1>
      <p class="muted">Brief for your next shot. Not optional. Aligned to your positioning.</p>
      <div class="meta">
        <span>Generated {today}</span>
        <span>·</span>
        <span>For {name}</span>
      </div>
    </div>

    <h2>The Working Brief</h2>
    <p>The current photo signals corporate competence. The new positioning signals systems builder. The photo has to match.</p>

    <h3>Setting</h3>
    <p>At your actual desk with your working setup visible. Laptop open. Second monitor showing a workflow canvas, dashboard, terminal, or n8n diagram. Not a screensaver. Not a stock photo background.</p>

    <h3>Background</h3>
    <p>Real workspace. Cables visible. Mechanical keyboard, notebook, second screen. The slight mess of a working environment outperforms the sterility of a blank wall every time.</p>

    <h3>Framing</h3>
    <p>Head and shoulders, slight three-quarter turn toward camera, body angled 15 degrees off-center. Not passport symmetry. Enough of the desk visible to read the context.</p>

    <h3>Expression</h3>
    <p>The face of someone who has already solved the problem you are about to describe. Calm. Direct. No performance of warmth.</p>

    <h3>Clothing</h3>
    <p>Dark fitted crewneck or plain collared shirt. No suit jacket. No tie. The suit signals boardroom. You are not boardroom. You are the person the boardroom calls.</p>

    <h3>Lighting</h3>
    <p>Natural window light from your left or right side. Soft, directional. Overcast daylight is better than direct sun. No ring light halo. No frontal flash flatness.</p>

    <h2>What to Avoid</h2>
    <ul style="color: #b8b8b8; padding-left: 24px; margin: 16px 0;">
      <li style="margin-bottom: 10px;">The blurred-background portrait mode that tries to hide the workspace — it strips the environmental proof your positioning depends on.</li>
      <li style="margin-bottom: 10px;">Suit jackets or ties that signal corporate consultant rather than systems builder.</li>
      <li style="margin-bottom: 10px;">The centered symmetrical pose that looks like every other headshot in the feed.</li>
      <li style="margin-bottom: 10px;">Smiles calibrated for a consulting firm brochure.</li>
      <li style="margin-bottom: 10px;">Studio backdrops, blank walls, or visibly-rented spaces.</li>
    </ul>

    <h2>Equipment</h2>
    <p>You do not need a photographer. A well-set phone on a tripod with a clean workspace visible behind you outperforms a studio shot for this positioning. Use the timer or have someone press the button.</p>

    <h2>Camera Settings (Phone)</h2>
    <ul style="color: #b8b8b8; padding-left: 24px; margin: 16px 0;">
      <li style="margin-bottom: 10px;">Use your main camera, not the front-facing one.</li>
      <li style="margin-bottom: 10px;">Set focus on your eyes manually before pressing the shutter.</li>
      <li style="margin-bottom: 10px;">Disable beauty filters and auto-skin-smoothing.</li>
      <li style="margin-bottom: 10px;">Shoot in landscape orientation, then crop to LinkedIn's 400x400 square or 800x800 high-res.</li>
    </ul>

    <h2>Final Check Before Uploading</h2>
    <p>The photo is the first signal the algorithm reads against your profile. It must match the brief above before it goes live.</p>

    <footer>
      Generated by Alex — The LinkedIn Alchemist · Inspirit Vision
    </footer>
    """
    return _html_doc(f"Photo Direction — {name}", body)


# ─── Main handler ────────────────────────────────────────────────────────────

def _build_psychographic_profile(data: dict, client: OpenAI) -> str:
    """
    LLM-generated psychological profile of the exec across all 5 HIP dimensions.
    This is the most personal deliverable — shows the exec who they are and why
    their positioning decisions are coherent with their actual identity.
    """
    name = data["exec_name"]
    today = __import__('datetime').datetime.now().strftime("%B %d, %Y")

    # Build HIP synthesis block for LLM
    hip_block = ""
    for idx in range(1, 6):
        d = data["hip"].get(idx, {})
        hip_block += f"Dimension {idx} ({d.get('name', '')}):\n"
        hip_block += f"  Answer: {d.get('answer', '')[:200]}\n"
        hip_block += f"  Synthesis: {d.get('synthesis', '')[:400]}\n\n"

    system = (
        "You are writing a professional psychographic profile for a senior marketer. "
        "The profile is based on their responses across 5 identity dimensions. "
        "Write in a direct, insightful tone — not clinical, not flattering. "
        "Name what you actually see. This is the document the exec reads to understand "
        "why their profile was rewritten the way it was. "
        "Output clean HTML sections only — no DOCTYPE or body tags. "
        "Use <h2> for section headings, <p> for paragraphs, "
        "<blockquote> for key insights. No lists. "
        "Do NOT use words: transformative, impactful, journey, passionate, leverage, "
        "synergy, innovative, groundbreaking, dynamic, cutting-edge."
    )

    user = f"""Executive HIP data:

{hip_block}
Positioning sentence: {data.get('positioning', '')[:300]}
Tone archetype: {data.get('tone', 'The Curator')}

Write the Psychographic Profile for {name}. Structure it in 5 sections:

1. The Professional Paradox
   Name the central tension in how this person presents vs. who they actually are.
   Be specific — use their actual career arc and choices as evidence.

2. Decision Architecture
   How this person makes professional decisions. What pattern shows up across the
   5 dimensions. What they optimize for, what they avoid.

3. The Audience They're Actually Writing For
   Not the demographic they listed — the psychological profile of the reader they
   actually understand from the inside, and why.

4. What This Profile Is Built To Do
   Why the rewritten LinkedIn sections look the way they do. How each decision —
   headline, about, skills, experience — connects back to the HIP findings.

5. The One Thing To Protect
   The single sharpest element of their positioning that must not be softened,
   genericized, or compromised as their profile grows.

Each section: 2-4 paragraphs. No bullet points. Commit to specific readings."""

    try:
        resp = client.chat.completions.create(
            model=TEXT_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=2500,
        )
        profile_html = (resp.choices[0].message.content or "").strip()
        # Strip any markdown fences the model might add
        profile_html = profile_html.strip("` \n").replace("```html", "").replace("```", "").strip()
    except Exception as e:
        profile_html = f"<p>Psychographic profile generation failed: {str(e)[:200]}</p>"

    body = f"""
    <div class="hero">
      <h1>Psychographic Profile</h1>
      <p class="muted">Who you are and why the profile was built this way.</p>
      <div class="meta">
        <span>Generated {today}</span>
        <span>·</span>
        <span>For {_esc(name)}</span>
        <span>·</span>
        <span>Confidential</span>
      </div>
    </div>

    <div class="profile-note">
      <p>This document is generated from your responses across the 5 HIP dimensions.
      It is not a coaching report. It is an explanation of the decisions made in your
      LinkedIn rewrite — and a record of the positioning logic behind them.</p>
    </div>

    {profile_html}
"""

    extra_css = """
    .profile-note {
      background: #141414;
      border: 1px solid #2a2a2a;
      border-left: 3px solid #888888;
      border-radius: 6px;
      padding: 14px 18px;
      margin: 24px 0;
      color: #666666;
      font-size: 13px;
    }
    blockquote {
      border-left: 3px solid #4a9eff;
      padding: 12px 0 12px 20px;
      margin: 20px 0;
      color: #d0d0d0;
      font-style: italic;
    }
    """

    return _html_doc(f"Psychographic Profile — {_esc(name)}", body, extra_css)


def handle_phase_5_turn(
    slack_uid: str,
    inbound_message: str,
    supabase: Client,
    client: OpenAI,
) -> dict:
    """
    Returns dict with 'text' (Slack message) and 'files' (list of file paths).
    The slack_listener uploads each file to the user's DM.
    """
    state = get_state(supabase, slack_uid)
    if not state:
        return {"text": "Lost the session. Tell Imran.", "files": []}

    current_phase = state.get("current_phase")

    # Already complete — re-deliver
    if current_phase == "phase_5_complete":
        return _redeliver_files(slack_uid, supabase)

    # Generate everything
    return _generate_all(slack_uid, supabase, client)


def _generate_all(slack_uid: str, supabase: Client, client: OpenAI) -> dict:
    """Generate all 4 deliverables, write to disk, return file paths."""
    # Mark in-progress immediately so concurrent messages do not re-trigger generation
    update_state(supabase, slack_uid, {"current_phase": "phase_5_in_progress"})
    out_dir = _output_dir(slack_uid)
    ts = _timestamp()
    files = []
    notes = []

    # Load all session data once
    data = _load_full_session_data(supabase, slack_uid)
    name_slug = re.sub(r'[^\w]+', '_', data['exec_name'].lower())[:30]

    # 1. Session Report
    report_path = out_dir / f"session_report_{name_slug}_{ts}.html"
    report_path.write_text(_build_session_report(data), encoding="utf-8")
    files.append(str(report_path))
    notes.append("• Session Report — full transformation summary")

    # 2. 90-Day Content Plan
    try:
        plan_path = out_dir / f"content_plan_{name_slug}_{ts}.html"
        plan_path.write_text(_generate_content_plan(data, client), encoding="utf-8")
        files.append(str(plan_path))
        notes.append("• 90-Day Content Plan — twelve posts across three pillars")
    except Exception as e:
        notes.append(f"• 90-Day Content Plan — generation failed: {str(e)[:100]}")

    # 3. Banner Image (Nano Banana 3)
    img_bytes, img_status = _generate_banner_image(data)
    if img_bytes:
        banner_path = out_dir / f"linkedin_banner_{name_slug}_{ts}.png"
        banner_path.write_bytes(img_bytes)
        files.append(str(banner_path))
        notes.append("• LinkedIn Banner — 1584x396 PNG, ready to upload")
    else:
        # Fall back to a banner spec text file
        spec_path = out_dir / f"banner_spec_{name_slug}_{ts}.txt"
        spec_path.write_text(
            f"Banner generation failed: {img_status}\n\n"
            f"Manual instructions:\n\n"
            f"Open Canva. Create a 1584x396 px design.\n"
            f"Background: solid #0A0A0A (near-black).\n"
            f"Line 1 (white, 36pt bold, left 60% of canvas, vertically centered):\n"
            f"  I Build the Marketing Infrastructure.\n\n"
            f"Line 2 (#888888, 14pt regular, 24px below Line 1):\n"
            f"  AI · RevOps · Workflow Architecture\n\n"
            f"Right 40% of canvas: empty dark space.\n",
            encoding="utf-8",
        )
        files.append(str(spec_path))
        notes.append(f"• Banner Spec — image generation failed, manual brief delivered ({img_status[:80]})")

    # 4. Photo Guidance
    photo_path = out_dir / f"photo_direction_{name_slug}_{ts}.html"
    photo_path.write_text(_build_photo_guidance(data), encoding="utf-8")
    files.append(str(photo_path))
    notes.append("• Photo Direction — brief for your next profile shot")

    # 5. Profile Copy Document
    try:
        copy_path = out_dir / f"profile_copy_{name_slug}_{ts}.html"
        copy_path.write_text(_build_profile_copy(data), encoding="utf-8")
        files.append(str(copy_path))
        notes.append("• Profile Copy — all 5 sections ready to paste into LinkedIn")
    except Exception as e:
        notes.append(f"• Profile Copy — generation failed: {str(e)[:80]}")

    # 6. Psychographic Profile
    try:
        psycho_path = out_dir / f"psychographic_profile_{name_slug}_{ts}.html"
        psycho_path.write_text(_build_psychographic_profile(data, client), encoding="utf-8")
        files.append(str(psycho_path))
        notes.append("• Psychographic Profile — who you are and why the profile was built this way")
    except Exception as e:
        notes.append(f"• Psychographic Profile — generation failed: {str(e)[:80]}")

    # Mark complete
    transition_to(supabase, slack_uid, "phase_5_complete", {})
    write_data(supabase, slack_uid, "phase_5", "phase_5_files",
               json.dumps(files), confirmed=True)

    notes_block = "\n".join(notes)
    text = (
        f"🚀 *Phase 5 Complete: Session Report Delivered*\n\n"
        f"Six deliverables, attached below:\n\n"
        f"{notes_block}\n\n"
        f"──────────\n\n"
        f"_Each file is a complete artifact. The Session Report and Content Plan "
        f"open in any browser. The banner is ready to upload directly to LinkedIn._\n\n"
        f"_The transformation is shipped. Now you publish it._"
    )
    return {"text": text, "files": files}


def _redeliver_files(slack_uid: str, supabase: Client) -> dict:
    """If exec asks again after Phase 5 complete, re-send the files."""
    files_json = read_data(supabase, slack_uid, "phase_5_files")
    if not files_json:
        return {
            "text": "Phase 5 was marked complete but no files found. Type *regenerate* to rebuild.",
            "files": [],
        }
    try:
        files = json.loads(str(files_json))
        files = [f for f in files if Path(f).exists()]
        if not files:
            return {
                "text": "Phase 5 files were generated but are no longer on disk. Type *regenerate* to rebuild.",
                "files": [],
            }
        return {
            "text": "Re-sending your Phase 5 deliverables:",
            "files": files,
        }
    except Exception:
        return {
            "text": "Could not load previous files. Type *regenerate* to rebuild.",
            "files": [],
        }
