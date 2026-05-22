"""
Alex — Session Data Store
==========================
Wrapper around the alchemist_session_data table. Every confirmed answer,
dimension synthesis, and decision lives here, keyed on (slack_uid, data_key).

Data keys follow a convention:
  phase_0_dim_1_answer           — exec's answer to Dim 1 (single deep question)
  phase_0_dim_1_synthesis        — Alex's synthesis of Dim 1
  phase_0_dim_1_confirmed        — true/false
  phase_0_dim_1_correction       — exec's correction text if synthesis was wrong
  phase_0_dim_N_*                — same pattern for dims 2-5
  linkedin_pdf_text              — extracted PDF text
  linkedin_profile_url           — exec's URL
  exec_full_name                 — name extracted from PDF or self-reported
"""

import json
from typing import Any, Dict, List, Optional

from supabase import Client


def write_data(
    supabase: Client,
    slack_uid: str,
    phase: str,
    data_key: str,
    data_value: Any,
    step: Optional[str] = None,
    confirmed: bool = False,
) -> None:
    """
    Insert or upsert a piece of session data. Overwrites if data_key already
    exists for this slack_uid (we treat (slack_uid, data_key) as logically unique).
    """
    payload = data_value
    if not isinstance(payload, (dict, list)):
        payload = {"value": data_value}

    try:
        # Check if row exists
        existing = (
            supabase.table("alchemist_session_data")
            .select("id")
            .eq("slack_uid", slack_uid)
            .eq("data_key", data_key)
            .execute()
        )
        if existing.data:
            row_id = existing.data[0]["id"]
            supabase.table("alchemist_session_data").update({
                "data_value": payload,
                "phase": phase,
                "step": step,
                "confirmed": confirmed,
            }).eq("id", row_id).execute()
        else:
            supabase.table("alchemist_session_data").insert({
                "slack_uid": slack_uid,
                "phase": phase,
                "step": step,
                "data_key": data_key,
                "data_value": payload,
                "confirmed": confirmed,
            }).execute()
    except Exception as e:
        print(f"[alex.session_data] write error key={data_key}: {e}")


def read_data(supabase: Client, slack_uid: str, data_key: str) -> Optional[Any]:
    """Read a single key's value. Returns the raw value (unwrapping the {"value": ...} envelope if present)."""
    try:
        res = (
            supabase.table("alchemist_session_data")
            .select("data_value")
            .eq("slack_uid", slack_uid)
            .eq("data_key", data_key)
            .execute()
        )
        if not res.data:
            return None
        v = res.data[0]["data_value"]
        if isinstance(v, dict) and "value" in v and len(v) == 1:
            return v["value"]
        return v
    except Exception as e:
        print(f"[alex.session_data] read error key={data_key}: {e}")
        return None


def read_all_keys(supabase: Client, slack_uid: str, key_prefix: str = "") -> Dict[str, Any]:
    """Read all keys for a user, optionally filtered by prefix. Returns key → value dict."""
    try:
        q = supabase.table("alchemist_session_data").select("data_key, data_value").eq("slack_uid", slack_uid)
        res = q.execute()
        out = {}
        for row in (res.data or []):
            key = row["data_key"]
            if key_prefix and not key.startswith(key_prefix):
                continue
            v = row["data_value"]
            if isinstance(v, dict) and "value" in v and len(v) == 1:
                v = v["value"]
            out[key] = v
        return out
    except Exception as e:
        print(f"[alex.session_data] read_all_keys error: {e}")
        return {}


def get_phase_0_progress(supabase: Client, slack_uid: str) -> Dict[str, Any]:
    """
    Convenience: returns a structured snapshot of all Phase 0 answers and
    syntheses captured so far. Used by the prompt assembler to give Opus
    full continuity context across dimensions.
    """
    all_keys = read_all_keys(supabase, slack_uid, key_prefix="phase_0_")
    progress = {
        "dimensions": {},
        "linkedin_pdf_text": read_data(supabase, slack_uid, "linkedin_pdf_text"),
        "linkedin_profile_url": read_data(supabase, slack_uid, "linkedin_profile_url"),
        "exec_full_name": read_data(supabase, slack_uid, "exec_full_name"),
    }
    for dim_idx in range(1, 6):
        progress["dimensions"][dim_idx] = {
            "answer": all_keys.get(f"phase_0_dim_{dim_idx}_answer"),
            "synthesis": all_keys.get(f"phase_0_dim_{dim_idx}_synthesis"),
            "confirmed": bool(all_keys.get(f"phase_0_dim_{dim_idx}_confirmed")),
            "correction": all_keys.get(f"phase_0_dim_{dim_idx}_correction"),
        }
    return progress
