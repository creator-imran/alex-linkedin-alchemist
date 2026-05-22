"""
Alex — LinkedIn Asset Ingestion
================================
Handles file uploads from Slack DMs:
  - LinkedIn PDF profile exports (parsed with pdfplumber, full text extracted)
  - Screenshots (stored as-is, not parsed in Phase 2 — content goes via vision in Phase 3+)
  - Other files (logged but ignored)

All files are downloaded from Slack's CDN to /Users/imran.shaikh/my_marketing_team/storage/alex/{slack_uid}/
and a row is written to alchemist_assets in Supabase.
"""

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

from supabase import Client


# Storage root — local to Imran's Mac. Created on first use per exec.
STORAGE_ROOT = Path.home() / "my_marketing_team" / "storage" / "alex"


def _ensure_user_dir(slack_uid: str) -> Path:
    user_dir = STORAGE_ROOT / slack_uid
    user_dir.mkdir(parents=True, exist_ok=True)
    return user_dir


def _classify_file(file_obj: Dict) -> str:
    """
    Slack file objects have 'mimetype' and 'name'. Decide if this is a
    LinkedIn PDF, a screenshot, or something else.
    """
    mimetype = (file_obj.get("mimetype") or "").lower()
    name = (file_obj.get("name") or "").lower()
    if mimetype == "application/pdf" or name.endswith(".pdf"):
        return "linkedin_pdf"
    if mimetype.startswith("image/") or any(
        name.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".gif", ".webp")
    ):
        return "screenshot"
    return "other"


def _download_from_slack(file_obj: Dict, dest_path: Path, bot_token: str) -> bool:
    """Download a file from Slack's CDN. Slack files require auth header."""
    url = file_obj.get("url_private_download") or file_obj.get("url_private")
    if not url:
        print(f"[alex.ingestion] no URL on file: {file_obj.get('name')}")
        return False
    try:
        r = requests.get(url, headers={"Authorization": f"Bearer {bot_token}"}, timeout=30)
        if r.status_code != 200:
            print(f"[alex.ingestion] Slack download {r.status_code} for {file_obj.get('name')}")
            return False
        with open(dest_path, "wb") as f:
            f.write(r.content)
        return True
    except Exception as e:
        print(f"[alex.ingestion] download error: {e}")
        return False


def _extract_pdf_text(pdf_path: Path) -> Optional[str]:
    """
    Extract all text from a LinkedIn PDF using pdfplumber.
    LinkedIn's PDF export is text-native (not scanned), so this works cleanly.
    """
    try:
        import pdfplumber
    except ImportError:
        print("[alex.ingestion] pdfplumber not installed. Run: pip3 install pdfplumber --break-system-packages")
        return None

    try:
        chunks = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                t = page.extract_text() or ""
                if t.strip():
                    chunks.append(t)
        full = "\n\n".join(chunks).strip()
        return full if full else None
    except Exception as e:
        print(f"[alex.ingestion] pdfplumber error on {pdf_path}: {e}")
        return None


def _extract_name_from_pdf_text(text: str) -> Optional[str]:
    """
    LinkedIn PDFs typically have the person's full name on line 1 or 2.
    Heuristic: take the first non-empty line that looks like 'First Last' or 'First M Last'.
    """
    if not text:
        return None
    for line in text.split("\n")[:5]:
        line = line.strip()
        # Likely a name: 2-4 words, all start uppercase, no digits, no punctuation except hyphens/apostrophes
        if re.match(r"^[A-Z][a-zA-Z'\-]+(\s[A-Z][a-zA-Z'\-]+){1,3}$", line):
            return line
    return None


# ─── URL detection ──────────────────────────────────────────────────────────
LINKEDIN_URL_PATTERN = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_%/]+",
    re.IGNORECASE,
)


def extract_linkedin_url(text: str) -> Optional[str]:
    """Pull a LinkedIn profile URL out of message text, if present."""
    if not text:
        return None
    match = LINKEDIN_URL_PATTERN.search(text)
    if not match:
        return None
    url = match.group(0)
    if not url.startswith("http"):
        url = "https://" + url
    # Slack sometimes wraps URLs in <...> or <...|label> — strip any trailing junk
    url = url.rstrip(">|").rstrip(",.")
    return url


# ─── Main ingest function ───────────────────────────────────────────────────
def ingest_files(
    slack_uid: str,
    files: List[Dict],
    supabase: Client,
    bot_token: str,
) -> Dict:
    """
    Process all files attached to a single Slack DM.
    Returns a summary: {'pdf_received': bool, 'screenshot_count': int, 'extracted_text': str|None, 'extracted_name': str|None}
    """
    user_dir = _ensure_user_dir(slack_uid)
    summary = {
        "pdf_received": False,
        "screenshot_count": 0,
        "extracted_text": None,
        "extracted_name": None,
    }

    for f in files:
        asset_type = _classify_file(f)
        slack_file_id = f.get("id")
        slack_file_name = f.get("name", "unknown")
        # Make a local filename safe: prefix with file id
        local_name = f"{slack_file_id}_{slack_file_name}"
        dest = user_dir / local_name

        ok = _download_from_slack(f, dest, bot_token)
        if not ok:
            continue

        extracted_text = None
        if asset_type == "linkedin_pdf":
            extracted_text = _extract_pdf_text(dest)
            summary["pdf_received"] = True
            if extracted_text:
                summary["extracted_text"] = extracted_text
                summary["extracted_name"] = _extract_name_from_pdf_text(extracted_text)
        elif asset_type == "screenshot":
            summary["screenshot_count"] += 1

        # Write to alchemist_assets
        try:
            supabase.table("alchemist_assets").insert({
                "slack_uid": slack_uid,
                "asset_type": asset_type,
                "slack_file_id": slack_file_id,
                "slack_file_name": slack_file_name,
                "local_path": str(dest),
                "extracted_text": extracted_text,
            }).execute()
        except Exception as e:
            print(f"[alex.ingestion] Supabase asset insert error: {e}")

    return summary
