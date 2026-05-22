"""
Alex — Slack Listener (Build Phase 2)
======================================
Updated for Phase 2 to handle:
  - Cascade responses (list of messages with delays — for the welcome sequence)
  - File uploads on inbound DMs (LinkedIn PDF + screenshots)
  - State-aware response routing (router decides what comes next based on phase)

The router returns:
  - str                                        → send as one message
  - {'cascade': [str, ...], 'delay_seconds':}  → send sequentially with delay
  - List[str]                                  → send sequentially with default 2.5s delay
"""

import os

from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path.home() / ".openclaw" / ".env")
import sys
import time
from typing import Dict, List, Union

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

# Ensure sibling modules are importable when launched by launchd
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _THIS_DIR)

from intent_classifier import classify
from response_router import route, ensure_exec_profile, get_history
import sys as _sys
_sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent.parent / 'alchemist'))
from knowledge_loader import preload_all

app = App(token=os.environ["ALEX_SLACK_BOT_TOKEN"])

DEFAULT_CASCADE_DELAY = 2.5


# ─── Authorization ───────────────────────────────────────────────────────────

# ─── Phase 5 file upload helper (added by deploy_phase5.py) ─────────────────
def _upload_phase5_files(client, channel: str, files: list, fallback_text: str):
    """
    Upload Phase 5 deliverable files to the Slack DM.
    - HTML files are bundled into a single ZIP (Slack shows HTML as code snippets)
    - PNG banner is uploaded directly (displays as an image in Slack)
    - Channel ID is resolved from U... → D... if needed
    """
    import os
    import zipfile
    import tempfile
    from pathlib import Path as _Path

    if not files:
        return

    # Resolve DM channel ID if passed a user UID (U...) instead of channel ID (D...)
    dm_channel = channel
    if channel.startswith("U"):
        try:
            r = client.conversations_open(users=[channel])
            dm_channel = r["channel"]["id"]
        except Exception as e:
            print(f"[alex.listener] could not resolve DM channel: {e}")

    # Split files into HTML/other vs PNG
    html_files = [f for f in files if f.endswith(".html") or f.endswith(".htm")]
    png_files  = [f for f in files if f.endswith(".png")]
    other_files = [f for f in files
                   if not f.endswith(".html") and not f.endswith(".htm")
                   and not f.endswith(".png")]

    # 1. Bundle HTML files into one ZIP
    if html_files:
        try:
            tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
            tmp.close()
            with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as zf:
                for fpath in html_files:
                    if os.path.exists(fpath):
                        zf.write(fpath, os.path.basename(fpath))
            zip_size = os.path.getsize(tmp.name)
            print(f"[alex.listener] zipping {len(html_files)} HTML files → {zip_size} bytes")
            with open(tmp.name, "rb") as fh:
                client.files_upload_v2(
                    channel=dm_channel,
                    file=fh,
                    filename="alex_deliverables.zip",
                    title="Alex Deliverables — open files in browser",
                )
            os.unlink(tmp.name)
            print(f"[alex.listener] ZIP uploaded successfully")
        except Exception as e:
            print(f"[alex.listener] ZIP upload failed: {e}")
            # Fallback: try uploading HTML files individually as text snippets
            for fpath in html_files:
                if not os.path.exists(fpath):
                    continue
                try:
                    fname = os.path.basename(fpath)
                    with open(fpath, "rb") as fh:
                        client.files_upload_v2(
                            channel=dm_channel,
                            file=fh,
                            filename=fname,
                            title=fname.replace("_", " ").replace(".html", ""),
                        )
                except Exception as e2:
                    print(f"[alex.listener] individual upload failed for {fname}: {e2}")

    # 2. Upload PNG banner directly (shows as image in Slack)
    for fpath in png_files:
        if not os.path.exists(fpath):
            continue
        try:
            fname = os.path.basename(fpath)
            with open(fpath, "rb") as fh:
                client.files_upload_v2(
                    channel=dm_channel,
                    file=fh,
                    filename=fname,
                    title="LinkedIn Banner — 1584×396px, ready to upload",
                )
            print(f"[alex.listener] PNG uploaded: {fname}")
        except Exception as e:
            print(f"[alex.listener] PNG upload failed: {e}")

    # 3. Any other file types
    for fpath in other_files:
        if not os.path.exists(fpath):
            continue
        try:
            fname = os.path.basename(fpath)
            with open(fpath, "rb") as fh:
                client.files_upload_v2(
                    channel=dm_channel,
                    file=fh,
                    filename=fname,
                    title=fname,
                )
        except Exception as e:
            print(f"[alex.listener] upload failed for {fname}: {e}")

def _authorized_uids() -> set:
    raw = os.environ.get("ALEX_AUTHORIZED_UIDS", "")
    return {uid.strip() for uid in raw.split(",") if uid.strip()}


def _is_authorized(slack_uid: str) -> bool:
    authorized = _authorized_uids()
    if not authorized:
        return True  # open during dev; enforce in production via env var
    return slack_uid in authorized


# ─── Cascade sender ──────────────────────────────────────────────────────────
def _send_response(say, response: Union[str, List[str], Dict], client=None, channel: str = '') -> None:
    """
    Send the router's response. Handles all three return shapes.
    """
    if isinstance(response, dict) and 'files' in response:
        say(response.get('text', ''))
        _upload_phase5_files(
            client, channel,
            response.get('files', []),
            response.get('text', ''),
        )
        return

    if isinstance(response, str):
        say(response)
        return

    if isinstance(response, dict) and "cascade" in response:
        messages = response["cascade"]
        delay = float(response.get("delay_seconds") or DEFAULT_CASCADE_DELAY)
        for i, msg in enumerate(messages):
            say(msg)
            if i < len(messages) - 1:
                time.sleep(delay)
        return

    if isinstance(response, list):
        for i, msg in enumerate(response):
            say(msg)
            if i < len(response) - 1:
                time.sleep(DEFAULT_CASCADE_DELAY)
        return

    # Unknown type — coerce to string
    say(str(response))


# ─── Slack event handler ─────────────────────────────────────────────────────
@app.event("message")
def handle_message_events(body, say, logger, client):
    event = body.get("event", {})

    # Skip bot messages and edits
    if event.get("subtype") == "bot_message":
        return
    if event.get("subtype") == "message_changed":
        return

    # DMs only
    if event.get("channel_type") != "im":
        return

    user_id = event.get("user")
    text = (event.get("text") or "").strip()
    files = event.get("files") or []

    if not user_id:
        return
    if not text and not files:
        return

    # Authorization
    if not _is_authorized(user_id):
        say(
            "Hi — I'm Alex, the executive coaching agent for Inspirit Vision. "
            "I work with a specific group of executives on a structured project. "
            "If you'd like to be onboarded, please reach out to Imran directly."
        )
        return

    ensure_exec_profile(user_id)

    print(f"[alex] DM from {user_id}: {text[:80]}{'...' if len(text) > 80 else ''}")
    if files:
        print(f"[alex]   ({len(files)} file(s) attached)")

    intent = classify(text, has_files=bool(files))
    print(f"[alex] Intent: {intent}")

    history = get_history(user_id)
    response = route(intent, user_id, text, history, files=files)

    _send_response(say, response, client=client, channel=event.get('channel', ''))


@app.event("app_mention")
def handle_app_mention(body, say, logger):
    say(
        "Hi — I'm Alex. I work with executives via direct messages, not in channels. "
        "DM me directly to start a session."
    )


# ─── Entrypoint ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Alex (Phase 2) is live and listening for DMs.")
    handler = SocketModeHandler(app, os.environ["ALEX_SLACK_APP_TOKEN"])
    preload_all()
    handler.start()
