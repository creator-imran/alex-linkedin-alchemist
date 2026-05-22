"""
Alex — Knowledge Loader
========================
Loads relevant knowledge files into system prompts based on the current phase.

Key design decisions:
  1. Section-anchored loading. Files can be loaded in full or by section
     (e.g., "360brew_research_paper.md#part_iii"). This prevents a 30k-token
     paper being injected on every call.
  2. Token budget enforcement. Each phase key has a cap. If the loaded content
     exceeds the cap, it's truncated with a note.
  3. File-level caching. Files are read from disk once per Python process.
     Changes to files require restarting Alex to take effect.
  4. Additive-only. The loader adds a `{knowledge_block}` to the system prompt
     assembled by prompt_assembler.py. It does not replace anything.

Usage:
    from knowledge_loader import load_for_phase
    block = load_for_phase("phase_1_section_headline")
    # block is a formatted string ready to inject into a system prompt

Adding or updating knowledge:
    1. Edit the file in ~/my_marketing_team/agents/alex/knowledge/files/
    2. Restart Alex (the cache is process-level, not persisted)
    3. No code changes needed unless you're adding a new phase key
"""

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

# ─── Constants ───────────────────────────────────────────────────────────────
KNOWLEDGE_ROOT = Path(__file__).parent.parent / "knowledge"
FILES_DIR = KNOWLEDGE_ROOT / "files"
ROUTING_FILE = KNOWLEDGE_ROOT / "routing.json"

# Token budget per phase key (approximate chars / 4 ≈ tokens)
# Keeps knowledge injection from dominating the context window
PHASE_TOKEN_BUDGETS: Dict[str, int] = {
    "phase_0_question":          4_000,
    "phase_0_synthesis":         2_000,
    "phase_0_complete":          2_000,
    "phase_1_classification":    8_000,
    "phase_1_section_headline":  4_000,
    "phase_1_section_about":     4_000,
    "phase_1_section_skills":    4_000,
    "phase_1_section_experience": 4_000,
    "phase_1_section_featured":  3_000,
    "phase_1_section_banner_topcard": 3_000,
    "phase_1_section_photo":     3_000,
    "phase_1_section_activity":  4_000,
    "phase_1_closing":           2_000,
    "phase_2_positioning_3a":    6_000,
    "phase_2_positioning_3b":    6_000,
    "phase_2_positioning_3c":    4_000,
    "phase_3_headline":          6_000,
    "phase_3_about":             8_000,
    "phase_3_skills":            5_000,
    "phase_3_experience":        6_000,
    "phase_3_featured":          4_000,
    "phase_3_banner":            4_000,
    "phase_3_photo":             3_000,
    "phase_4_iteration":         8_000,
    "phase_5_content":           10_000,
}

DEFAULT_TOKEN_BUDGET = 5_000

# ─── File cache (process-level) ──────────────────────────────────────────────
_file_cache: Dict[str, str] = {}


def _load_file(filename: str) -> str:
    """Load a knowledge file from disk, with caching."""
    if filename in _file_cache:
        return _file_cache[filename]

    filepath = FILES_DIR / filename
    if not filepath.exists():
        print(f"[alex.knowledge_loader] WARNING: file not found: {filename}")
        _file_cache[filename] = f"(knowledge file {filename} not found)"
        return _file_cache[filename]

    try:
        content = filepath.read_text(encoding="utf-8")
        _file_cache[filename] = content
        return content
    except Exception as e:
        print(f"[alex.knowledge_loader] ERROR reading {filename}: {e}")
        _file_cache[filename] = f"(error reading {filename}: {e})"
        return _file_cache[filename]


def _extract_section(content: str, section_anchor: str) -> str:
    """
    Extract a section from a Markdown file by anchor name.

    The anchor maps to Markdown headings. If the anchor is "part_iii",
    we look for headings containing "Part III" or "part iii" (case-insensitive).

    If the section is not found, returns the full file content.
    """
    # Normalize anchor to readable form for matching
    anchor_readable = section_anchor.replace("_", " ").lower()

    lines = content.split("\n")
    start_idx = None
    start_level = None

    for i, line in enumerate(lines):
        if not line.startswith("#"):
            continue
        heading_text = re.sub(r"^#+\s*", "", line).lower()
        level = len(line) - len(line.lstrip("#"))

        if anchor_readable in heading_text:
            start_idx = i
            start_level = level
            break

    if start_idx is None:
        # Anchor not found — return full content with a note
        return content

    # Collect content until we hit a heading of the same or higher level
    section_lines = [lines[start_idx]]
    for line in lines[start_idx + 1:]:
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            if level <= start_level:
                break
        section_lines.append(line)

    return "\n".join(section_lines).strip()


def _parse_file_ref(ref: str):
    """
    Parse a file reference like "360brew_research_paper.md#part_iii"
    into (filename, section_anchor_or_None).
    """
    if "#" in ref:
        filename, anchor = ref.split("#", 1)
        return filename.strip(), anchor.strip()
    return ref.strip(), None


def _chars_to_approx_tokens(chars: int) -> int:
    return chars // 4


# ─── Public API ──────────────────────────────────────────────────────────────
def load_for_phase(phase_key: str) -> str:
    """
    Load and concatenate all knowledge content for the given phase key.
    Returns a formatted string ready to inject into a system prompt.
    If the phase key is unknown, returns an empty string (no-op).
    """
    # Load routing table
    if not ROUTING_FILE.exists():
        print(f"[alex.knowledge_loader] routing.json not found at {ROUTING_FILE}")
        return ""

    try:
        routing = json.loads(ROUTING_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[alex.knowledge_loader] error reading routing.json: {e}")
        return ""

    if phase_key not in routing:
        # Unknown phase — return empty (additive, so this is safe)
        return ""

    file_refs = routing[phase_key]
    budget_chars = PHASE_TOKEN_BUDGETS.get(phase_key, DEFAULT_TOKEN_BUDGET) * 4

    chunks = []
    total_chars = 0

    for ref in file_refs:
        filename, anchor = _parse_file_ref(ref)
        content = _load_file(filename)

        if anchor:
            content = _extract_section(content, anchor)

        if not content or content.startswith("("):
            continue

        # Enforce budget
        remaining = budget_chars - total_chars
        if remaining <= 0:
            print(f"[alex.knowledge_loader] budget exhausted for {phase_key}, skipping {ref}")
            break

        if len(content) > remaining:
            content = content[:remaining] + "\n\n[...knowledge truncated at token budget...]"
            total_chars += remaining
        else:
            total_chars += len(content)

        chunks.append(content)

    if not chunks:
        return ""

    # Format for injection
    block = (
        "\n\n---\n"
        "**KNOWLEDGE BASE — Reference for this turn:**\n\n"
        + "\n\n---\n\n".join(chunks)
        + "\n---\n"
    )
    return block


def preload_all() -> None:
    """
    Preload all knowledge files into cache at startup.
    Call this once in slack_listener.py to eliminate cold-read latency.
    """
    if not FILES_DIR.exists():
        print(f"[alex.knowledge_loader] knowledge/files directory not found: {FILES_DIR}")
        return

    count = 0
    for filepath in FILES_DIR.glob("*.md"):
        _load_file(filepath.name)
        count += 1
    print(f"[alex.knowledge_loader] preloaded {count} knowledge files from {FILES_DIR}")


def clear_cache() -> None:
    """Clear the file cache. Useful if files have been updated at runtime."""
    _file_cache.clear()
    print("[alex.knowledge_loader] cache cleared")
