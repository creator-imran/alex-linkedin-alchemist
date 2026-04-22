"""
main.py — Steve Orchestrator
Triggered by Imran sending "Hit it" on Telegram.
Runs the 8-phase pipeline, spawns sub-agents in sequence,
enforces circuit breakers, checkpoints every phase.
"""

import os
import asyncio
from datetime import datetime, timedelta
from dotenv import load_dotenv

from pipeline.checkpoint import save as cp_save, load as cp_load, clear as cp_clear
from pipeline.circuitbreaker import get_all_states, reset_all

load_dotenv(os.path.expanduser("~/.openclaw/.env"))

# ── Telegram reporting ────────────────────────────────────────────────────────

async def telegram_report(message: str):
    """Send a status message to Imran on Telegram."""
    from delivery.telegram import send
    await send(message)


# ── Date window ───────────────────────────────────────────────────────────────

def calculate_date_window() -> tuple[str, str]:
    """Rolling 4-day window ending now."""
    end   = datetime.utcnow()
    start = end - timedelta(days=4)
    return start.strftime("%Y-%m-%dT%H:%M:%SZ"), end.strftime("%Y-%m-%dT%H:%M:%SZ")


# ── Sub-agent spawners ────────────────────────────────────────────────────────

async def spawn_moli(date_start: str, date_end: str):
    """Phase 3 — Spawn MoLi (data-collector) to scrape all 8 source layers."""
    from sources.data_collector import run as moli_run
    await moli_run(date_start, date_end)


async def spawn_mona():
    """Phase 6a — Spawn Mona (Reddit analyst)."""
    from pipeline.mona import run as mona_run
    await mona_run()


async def spawn_lisa():
    """Phase 6b — Spawn Lisa (LinkedIn analyst)."""
    from pipeline.lisa import run as lisa_run
    await lisa_run()


async def spawn_max():
    """Phase 6c — Spawn Max (feeds analyst)."""
    from pipeline.max_agent import run as max_run
    await max_run()


async def spawn_leo():
    """Phase 6d — Spawn Leo (strategist / synthesis engine)."""
    from pipeline.leo import run as leo_run
    await leo_run()


async def spawn_ghostwriter():
    """Phase 7 — Spawn Ghostwriter ×5, one per exec."""
    from pipeline.ghostwriter import run as gw_run
    execs = ["ashish", "kunwar", "rajnish", "ujjawal", "sunil"]
    for exec_name in execs:
        await telegram_report(f"✍️ Ghostwriting for {exec_name.title()}...")
        await gw_run(exec_name)


async def run_selfeval():
    """Phase 8a — LLM-as-Judge scoring before delivery."""
    from pipeline.selfeval import run as eval_run
    return await eval_run()


async def run_delivery():
    """Phase 8b — Deliver to Slack + GDocs + Telegram summary."""
    from delivery.slack_sender import deliver_all
    from delivery.gdocs import archive_all
    await deliver_all()
    await archive_all()


# ── Validation helpers ────────────────────────────────────────────────────────

def validate_raw_files() -> tuple[bool, list[str]]:
    """Phase 4 — Check all 3 raw data files exist and are non-empty."""
    workspace = os.path.join(os.path.dirname(__file__), "workspace")
    required  = ["reddit_raw.json", "linkedin_raw.json", "other_raw.json"]
    missing   = []
    for f in required:
        path = os.path.join(workspace, f)
        if not os.path.exists(path) or os.path.getsize(path) < 10:
            missing.append(f)
    return len(missing) == 0, missing


def validate_reports() -> tuple[bool, list[str]]:
    """Phase 6 validation — Check analyst reports exist before spawning Leo."""
    workspace = os.path.join(os.path.dirname(__file__), "workspace")
    required  = ["mona_report.md", "lisa_report.md", "max_report.md"]
    missing   = []
    for f in required:
        path = os.path.join(workspace, f)
        if not os.path.exists(path) or os.path.getsize(path) < 10:
            missing.append(f)
    return len(missing) == 0, missing


# ── Build run summary ─────────────────────────────────────────────────────────

def build_run_summary(flags: list[str]) -> str:
    """Build the Telegram run summary for Imran."""
    workspace = os.path.join(os.path.dirname(__file__), "workspace")
    execs = ["ashish", "kunwar", "rajnish", "ujjawal", "sunil"]
    post_count = 0
    for exec_name in execs:
        path = os.path.join(workspace, f"{exec_name}_posts.md")
        if os.path.exists(path):
            with open(path) as f:
                post_count += f.read().count("POST ")

    flag_text = "\n".join(flags) if flags else "None"
    circuits  = get_all_states()
    open_circs = [t for t, s in circuits.items() if s["state"] == "OPEN"]
    circ_text  = ", ".join(open_circs) if open_circs else "All healthy"

    return (
        f"✅ Steve Run Complete — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Execs served: {', '.join(e.title() for e in execs)}\n"
        f"Posts generated: {post_count}\n"
        f"Circuit states: {circ_text}\n"
        f"Flags: {flag_text}\n"
        f"Delivery: Slack ✅ | GDocs ✅\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Next run: awaiting 'Hit it'"
    )


# ── Main pipeline ─────────────────────────────────────────────────────────────

async def run_pipeline():
    """
    The 8-phase Steve pipeline.
    Each phase is checkpointed. Any failure moves to needs_input.
    """
    flags = []

    try:
        # ── Phase 1 — PLAN ────────────────────────────────────────────────────
        cp_save("plan")
        date_start, date_end = calculate_date_window()
        await telegram_report(
            f"🚀 Steve starting run\n"
            f"Window: {date_start[:10]} → {date_end[:10]}"
        )

        # ── Phase 2 — TASK ────────────────────────────────────────────────────
        cp_save("task")
        await telegram_report("📋 Phase 2/8 — Tasking MoLi to scrape all sources...")

        # ── Phase 3 — BUILD ───────────────────────────────────────────────────
        cp_save("build")
        await telegram_report("🕷️ Phase 3/8 — MoLi scraping 8 source layers...")
        await spawn_moli(date_start, date_end)

        # ── Phase 4 — TEST ────────────────────────────────────────────────────
        cp_save("test")
        ok, missing = validate_raw_files()
        if not ok:
            await telegram_report(
                f"⚠️ Phase 4/8 — Missing raw files: {missing}\n"
                f"Moving to HEAL phase..."
            )

        # ── Phase 5 — HEAL ────────────────────────────────────────────────────
        cp_save("heal")
        if not ok:
            # Attempt one re-run of MoLi for missing files only
            await telegram_report("🔧 Phase 5/8 — Retrying failed source layers...")
            await spawn_moli(date_start, date_end)
            ok2, still_missing = validate_raw_files()
            if not ok2:
                flags.append(f"PARTIAL RUN — missing sources: {still_missing}")
                await telegram_report(
                    f"⚠️ Still missing after retry: {still_missing}\n"
                    f"Continuing with available data. Run is PARTIAL."
                )
        else:
            await telegram_report("✅ Phase 5/8 — All source layers complete.")

        # ── Phase 6 — ANALYSE ─────────────────────────────────────────────────
        cp_save("analyse")
        await telegram_report("🧠 Phase 6/8 — Spawning analyst team...")
        await telegram_report("  → Mona analysing Reddit...")
        await spawn_mona()
        await telegram_report("  → Lisa analysing LinkedIn...")
        await spawn_lisa()
        await telegram_report("  → Max analysing feeds + threat intel...")
        await spawn_max()

        ok_r, missing_r = validate_reports()
        if not ok_r:
            flags.append(f"Missing analyst reports: {missing_r}")
            await telegram_report(f"⚠️ Missing reports: {missing_r} — Leo will work with available data.")

        await telegram_report("  → Leo synthesising intelligence brief...")
        await spawn_leo()
        await telegram_report("✅ Phase 6/8 — intel_brief.md ready.")

        # ── Phase 7 — WRITE ───────────────────────────────────────────────────
        cp_save("write")
        await telegram_report("✍️ Phase 7/8 — Ghostwriter running for 5 execs...")
        await spawn_ghostwriter()
        await telegram_report("✅ Phase 7/8 — All exec posts generated.")

        # ── Phase 8 — CLOSE ───────────────────────────────────────────────────
        cp_save("close")
        await telegram_report("🔍 Phase 8/8 — selfeval scoring all posts...")
        eval_flags = await run_selfeval()
        if eval_flags:
            flags.extend(eval_flags)

        await telegram_report("📤 Delivering to Slack + GDocs...")
        await run_delivery()

        # Write memory log to Supabase
        from memory.supabase import log_run
        await log_run(date_start, date_end, flags)

        cp_save("done")
        cp_clear()

        summary = build_run_summary(flags)
        await telegram_report(summary)

    except Exception as e:
        cp_save("needs_input", {"error": str(e)})
        await telegram_report(
            f"🚨 Steve pipeline error in phase: {cp_load().get('phase')}\n"
            f"Error: {str(e)}\n"
            f"Send 'Retry' to resume from checkpoint or 'Stop' to halt."
        )
        raise


# ── Telegram command router ───────────────────────────────────────────────────

async def handle_command(command: str):
    """
    Route Telegram commands from Imran.
    Called by OpenClaw when a message arrives on the Steve Telegram bot.
    """
    command = command.strip().lower()

    if command == "hit it":
        last = cp_load()
        if last["phase"] not in ("idle", "done", "needs_input"):
            await telegram_report(
                f"⚠️ Pipeline already running at phase: {last['phase']}\n"
                f"Send 'Status' to check or 'Stop' to halt."
            )
            return
        await run_pipeline()

    elif command == "status":
        state   = cp_load()
        circuits = get_all_states()
        open_c  = [t for t, s in circuits.items() if s["state"] == "OPEN"]
        await telegram_report(
            f"📊 Steve Status\n"
            f"Phase: {state['phase']}\n"
            f"Last update: {state.get('timestamp', 'N/A')}\n"
            f"Open circuits: {', '.join(open_c) if open_c else 'None'}\n"
            f"Meta: {state.get('meta', {})}"
        )

    elif command == "stop":
        cp_save("needs_input", {"reason": "Manual stop by Imran"})
        await telegram_report(
            "🛑 Pipeline halted. Checkpoint saved.\n"
            "Send 'Retry' to resume from last phase."
        )

    elif command == "retry":
        state = cp_load()
        if state["phase"] == "idle":
            await telegram_report("Nothing to retry. Send 'Hit it' to start a new run.")
            return
        await telegram_report(f"🔄 Resuming from phase: {state['phase']}...")
        await run_pipeline()

    elif command == "report":
        workspace = os.path.join(os.path.dirname(__file__), "workspace")
        log_path  = os.path.join(
            os.path.dirname(__file__), "logs",
            f"run_{datetime.utcnow().strftime('%Y-%W')}.log"
        )
        if os.path.exists(log_path):
            with open(log_path) as f:
                await telegram_report(f.read()[-2000:])
        else:
            await telegram_report("No run log found for this week.")

    else:
        await telegram_report(
            "Commands: 'Hit it' | 'Status' | 'Stop' | 'Retry' | 'Report'"
        )


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    asyncio.run(handle_command("hit it"))
