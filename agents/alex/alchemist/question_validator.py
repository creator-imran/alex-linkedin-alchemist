"""
Alex — Question + Output Validator
===================================
Pure-Python validators that scan model output before it's sent to Slack.
If a violation is found, the violation is returned and the caller decides
whether to retry the model with a corrective prompt or auto-fix.

Two classes of validation:
  1. Hard rules — em dashes, banned words. Must be auto-fixable.
  2. Soft rules — A-F format presence, format law adherence. May require regen.
"""

import re
from typing import List, Tuple, Dict


# ─── Banned words (from Space Instructions v3) ──────────────────────────────
BANNED_WORDS = {
    "additionally", "align with", "bolstered", "crucial", "delve",
    "emphasizing", "enhance", "ensuring", "fostering", "garner",
    "groundbreaking", "highlight", "intricate", "landscape",
    "meticulous", "pivotal", "profound", "renowned", "showcasing",
    "significant", "stands as", "serves as", "tapestry", "testament",
    "transformative", "underscore", "valuable", "vibrant",
}

# Multi-word banned phrases need separate handling (can't word-tokenize)
BANNED_PHRASES = ["align with", "stands as", "serves as"]


# ─── Em dash detection ──────────────────────────────────────────────────────
EM_DASH_PATTERN = re.compile(r"[—–]")  # em dash AND en dash both banned


def has_em_dashes(text: str) -> bool:
    return bool(EM_DASH_PATTERN.search(text))


def strip_em_dashes(text: str) -> str:
    """Replace em/en dashes with comma. Conservative substitution."""
    return EM_DASH_PATTERN.sub(",", text)


# ─── Banned word scan ───────────────────────────────────────────────────────
def find_banned_words(text: str) -> List[str]:
    """Returns list of banned words/phrases found in text (case-insensitive)."""
    found = []
    lower = text.lower()
    # Multi-word phrases first
    for phrase in BANNED_PHRASES:
        if phrase in lower:
            found.append(phrase)
    # Single-word checks (word-boundary regex to avoid substring false positives)
    for word in BANNED_WORDS:
        if word in BANNED_PHRASES:
            continue  # already checked
        # Skip "highlight" check if it appears only as a noun (e.g. "the highlights")
        # We're only banning the verb form, but safe approach is full ban for now.
        if re.search(rf"\b{re.escape(word)}\b", lower):
            found.append(word)
    return list(set(found))


# ─── A-F format check ──────────────────────────────────────────────────────
# A valid Phase 0 question response must contain options labelled A, B, C, D, E, F
# in roughly that order. We allow "A)", "A.", "A —" as separators.
A_F_PATTERNS = [
    re.compile(r'(?:^\s*A[.)\-]|>\s*\*?A[.*)])', re.MULTILINE),
    re.compile(r'(?:^\s*B[.)\-]|>\s*\*?B[.*)])', re.MULTILINE),
    re.compile(r'(?:^\s*C[.)\-]|>\s*\*?C[.*)])', re.MULTILINE),
    re.compile(r'(?:^\s*D[.)\-]|>\s*\*?D[.*)])', re.MULTILINE),
    re.compile(r'(?:^\s*E[.)\-]|>\s*\*?E[.*)])', re.MULTILINE),
    re.compile(r'(?:^\s*F[.)\-]|>\s*\*?F[.*)])', re.MULTILINE),
]


def has_a_through_f_options(text: str) -> Tuple[bool, List[str]]:
    """Returns (passes, missing_letters). Passes if all 6 letters present."""
    missing = []
    for letter, pattern in zip("ABCDEF", A_F_PATTERNS):
        if not pattern.search(text):
            missing.append(letter)
    return (len(missing) == 0, missing)


# ─── Top-level scan ─────────────────────────────────────────────────────────
def scan_output(text: str, must_have_options: bool = False) -> Dict:
    """
    Run all checks. Returns a dict:
      {
        'has_em_dashes': bool,
        'banned_words': list,
        'options_check_passes': bool,    (only meaningful if must_have_options=True)
        'missing_options': list,
        'auto_fixed_text': str,           (em-dash-stripped version)
        'is_acceptable': bool,            (overall verdict)
        'requires_regen': bool,           (if True, caller should retry the LLM call)
      }
    """
    em_dashes = has_em_dashes(text)
    banned = find_banned_words(text)

    options_pass, missing = (True, [])
    if must_have_options:
        options_pass, missing = has_a_through_f_options(text)

    fixed = strip_em_dashes(text) if em_dashes else text

    # Em dashes are auto-fixable. Banned words and missing options require regen.
    requires_regen = bool(banned) or (must_have_options and not options_pass)
    is_acceptable = not requires_regen  # post-auto-fix, em-dashes alone don't reject

    return {
        "has_em_dashes": em_dashes,
        "banned_words": banned,
        "options_check_passes": options_pass,
        "missing_options": missing,
        "auto_fixed_text": fixed,
        "is_acceptable": is_acceptable,
        "requires_regen": requires_regen,
    }


def build_corrective_feedback(scan_result: Dict) -> str:
    """
    If a regen is needed, build a short corrective prompt to send back to the
    LLM telling it specifically what to fix.
    """
    parts = []
    if scan_result["banned_words"]:
        parts.append(
            f"Your response contained banned words: {', '.join(scan_result['banned_words'])}. "
            "Rewrite without them. The full banned word list is in your system prompt."
        )
    if not scan_result["options_check_passes"]:
        parts.append(
            f"Your response was missing options labelled: {', '.join(scan_result['missing_options'])}. "
            "Every fact-finding question must offer A, B, C, D, E options plus F (Write Your Own). "
            "Rewrite the question with all six options present, each on its own line, "
            "starting with 'A.', 'B.', 'C.', 'D.', 'E.', 'F.'."
        )
    if not parts:
        parts.append("Please review and correct any rule violations in your previous response.")
    return " ".join(parts)
