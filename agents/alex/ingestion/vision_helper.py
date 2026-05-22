"""
Alex — Vision Helper
=====================
Loads screenshots from local storage and prepares them for Opus 4.7's vision
input. OpenRouter's chat completions API accepts images via the standard
OpenAI message schema:

  {"role": "user", "content": [
      {"type": "text", "text": "..."},
      {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
  ]}

Screenshots live at ~/my_marketing_team/storage/alex/{slack_uid}/
named like {slack_file_id}_image.png. We don't know which screenshot is which
section a priori — Slack just stored them in upload order. The audit's vision
analyzers handle this two ways:

  1. For Banner+Top Card and Photo audits, we let Opus *identify* which
     screenshot shows the top card by passing all 5 and asking it to find
     the right one in the prompt.
  2. For Featured audit, same approach — Opus picks the Featured-section
     screenshot from the available images.

This is more robust than asking the exec to label the screenshots, and it
matches how the Perplexity space worked.
"""

import base64
import mimetypes
import os
from pathlib import Path
from typing import Dict, List, Optional

from supabase import Client


STORAGE_ROOT = Path.home() / "my_marketing_team" / "storage" / "alex"


def _file_to_data_url(path: Path) -> Optional[str]:
    """Read a local image file and return a data URL (base64-encoded)."""
    if not path.exists():
        return None
    mime, _ = mimetypes.guess_type(str(path))
    if not mime or not mime.startswith("image/"):
        return None
    try:
        with open(path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        return f"data:{mime};base64,{b64}"
    except Exception as e:
        print(f"[alex.vision] failed to read {path}: {e}")
        return None


def list_screenshots(slack_uid: str, supabase: Client) -> List[Dict]:
    """
    Return all screenshot rows for this exec, with their local paths.
    Each row: {'id', 'slack_file_id', 'slack_file_name', 'local_path', 'data_url'}
    """
    try:
        res = (
            supabase.table("alchemist_assets")
            .select("id, slack_file_id, slack_file_name, local_path")
            .eq("slack_uid", slack_uid)
            .eq("asset_type", "screenshot")
            .order("uploaded_at")
            .execute()
        )
    except Exception as e:
        print(f"[alex.vision] supabase error: {e}")
        return []

    out = []
    for row in (res.data or []):
        local_path = row.get("local_path")
        if not local_path:
            continue
        path = Path(local_path)
        data_url = _file_to_data_url(path)
        if not data_url:
            print(f"[alex.vision] skipping unreadable screenshot: {local_path}")
            continue
        out.append({
            "id": row["id"],
            "slack_file_id": row.get("slack_file_id"),
            "slack_file_name": row.get("slack_file_name") or "screenshot",
            "local_path": local_path,
            "data_url": data_url,
        })
    return out


def build_vision_message_content(
    text_prompt: str,
    screenshots: List[Dict],
) -> List[Dict]:
    """
    Build the `content` array for a vision-enabled user message.
    Returns a list ready to drop into messages=[{"role":"user","content": <this>}].
    """
    content = [{"type": "text", "text": text_prompt}]
    for shot in screenshots:
        content.append({
            "type": "image_url",
            "image_url": {"url": shot["data_url"]},
        })
    return content
