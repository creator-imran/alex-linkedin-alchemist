"""
Alex — Findings Writer
=======================
Tiny helper that wraps the persistence pattern for Phase 1 audit findings.
Each section finding is stored under a structured key so Phase 2 (Positioning)
can read them all back cleanly.

Key naming convention:
    phase_1_classification_diagnosis     - top-level diagnosis
    phase_1_section_headline             - section finding text
    phase_1_section_about
    phase_1_section_skills
    phase_1_section_experience
    phase_1_section_featured
    phase_1_section_banner_topcard
    phase_1_section_photo
    phase_1_section_activity
    phase_1_audit_complete               - closing message
"""

from typing import Dict, Optional

from supabase import Client


# Stable section ordering for the audit walk
SECTION_SEQUENCE = [
    ("headline",        "Headline",            False, 1),
    ("about",           "About",               False, 2),
    ("skills",          "Skills",              False, 3),
    ("experience",      "Experience",          False, 4),
    ("featured",        "Featured",            True,  5),
    ("banner_topcard",  "Banner + Top Card",   True,  6),
    ("photo",           "Profile Photo",       True,  7),
    ("activity",        "Activity / Posts",    False, 8),
]


def section_meta(index: int) -> Optional[Dict]:
    """Look up section metadata by 1-based index."""
    for key, display, vision, idx in SECTION_SEQUENCE:
        if idx == index:
            return {
                "key": key,
                "display": display,
                "uses_vision": vision,
                "index": idx,
            }
    return None


def write_classification_diagnosis(
    supabase: Client,
    slack_uid: str,
    text: str,
) -> None:
    """Persist the top-level classification diagnosis."""
    from session_data import write_data
    write_data(
        supabase, slack_uid,
        phase="phase_1_audit",
        data_key="phase_1_classification_diagnosis",
        data_value=text,
        step="classification",
        confirmed=True,
    )


def write_section_finding(
    supabase: Client,
    slack_uid: str,
    section_key: str,
    text: str,
) -> None:
    """Persist a section finding."""
    from session_data import write_data
    write_data(
        supabase, slack_uid,
        phase="phase_1_audit",
        data_key=f"phase_1_section_{section_key}",
        data_value=text,
        step=f"section_{section_key}",
        confirmed=True,
    )


def write_audit_complete(
    supabase: Client,
    slack_uid: str,
    text: str,
) -> None:
    """Persist the audit closing message."""
    from session_data import write_data
    write_data(
        supabase, slack_uid,
        phase="phase_1_audit",
        data_key="phase_1_audit_complete",
        data_value=text,
        step="complete",
        confirmed=True,
    )


def get_all_findings(supabase: Client, slack_uid: str) -> Dict[str, str]:
    """Read every Phase 1 finding back, keyed by section key (or 'classification' / 'complete')."""
    from session_data import read_all_keys
    raw = read_all_keys(supabase, slack_uid, key_prefix="phase_1_")

    out = {}
    if "phase_1_classification_diagnosis" in raw:
        out["classification"] = raw["phase_1_classification_diagnosis"]
    for key, _display, _vision, _idx in SECTION_SEQUENCE:
        full_key = f"phase_1_section_{key}"
        if full_key in raw:
            out[key] = raw[full_key]
    if "phase_1_audit_complete" in raw:
        out["complete"] = raw["phase_1_audit_complete"]
    return out
