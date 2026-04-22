# AGENTS.md — Steve's Sub-Agent Team
# Version: 1.0 | April 2026
# Orchestrator: Steve (Gemini Pro)
# Pattern: Mani Masterclass — Orchestrator/Builder/Executor split
# Rule: Every sub-agent receives ONLY agents.md + tools.md + its data payload.
#       Steve's full session history is NEVER passed to any sub-agent.

---

## Orchestrator — Steve

Model:      gemini-2.5-pro
Role:       Pipeline orchestrator, phase gating, circuit breaker monitor,
            quality enforcement, Telegram reporting
Trigger:    Imran sends "Hit it" on Telegram
Context:    Loads SOUL.md + AGENTS.md + knowledge/360BREW.md +
            knowledge/EXEC_PERSONAS.md at run start
Spawns:     MoLi → Mona → Lisa → Max → Leo → Ghostwriter (×5)
State:      Reads/writes workspace/checkpoint.json between phases
Never:      Does any sub-agent's job itself

---

## Sub-Agent 1 — MoLi (Data Collector)

Model:      gemini-2.5-flash
Role:       Scraper. Hits all 8 source layers across the IAM/CIAM landscape.
            Splits outputs into three clean files for the analyst sub-agents.
Receives:   agents.md + tools.md + date_window (DATEWINDOW_START, DATEWINDOW_END)
Produces:
  workspace/reddit_raw.json      — 14 subreddit posts, rolling 4-day window
  workspace/linkedin_raw.json    — IAM practitioners, CISOs, vendor activity
  workspace/other_raw.json       — threat intel, vendor moves, analyst reports,
                                   academic standards, Nitter/X, Google News

Source Layers:
  Reddit (PRAW):        r/iam, r/zerotrust, r/ciso, r/IdentityManagement,
                        r/netsec, r/Infosec, r/cybersecurity, r/SIEM,
                        r/MSSP, r/grc, r/soc, r/soc2, r/ThreatHuntingDFIR, r/pam
  LinkedIn (Apify):     IAM practitioners, CISOs, identity vendors, Zero Trust
  Threat Intel (RSS):   The Hacker News, Bleeping Computer, CISA Advisories,
                        CISA Alerts, Krebs on Security, Dark Reading
  Vendor Moves (RSS):   Okta, SailPoint, CyberArk, Microsoft Security,
                        Ping Identity, ForgeRock, Delinea, BeyondTrust
  Analyst Reports (RSS):Gartner Newsroom, Forrester Blogs, KuppingerCole Blog
  Standards (GitHub):   NIST Cybersecurity, FIDO Alliance, OpenID Foundation,
                        github.com/kdeldycke/awesome-iam, OWASP ASVS
  X/Twitter (Nitter):   IAM, ZeroTrust, ITDR, CIAM — circuit-broken
  Google News:          identity security, CIAM breach, passwordless enterprise,
                        identity threat detection, non-human identity

Circuit Breakers:
  Reddit:   Retry once on rate limit. Flag to Steve if second failure.
  LinkedIn: 3-layer fallback — Apify → Google CSE → RSSHub. Flag if all fail.
  Nitter:   Circuit-broken by default. Skip gracefully, flag to Steve.
  Google:   Rotate 3 search terms, exponential backoff on quota block.

Success condition: All 3 raw files present in workspace/ with > 0 entries.
Failure condition: Any raw file missing or empty → Steve moves to needs_input.

---

## Sub-Agent 2 — Mona (Reddit Analyst)

Model:      gemini-2.5-flash
Role:       Reddit intelligence analyst. Reads raw Reddit data and extracts
            structured insights for the IAM/CIAM space.
Receives:   agents.md + tools.md + workspace/reddit_raw.json
Produces:   workspace/mona_report.md

Report structure:
  - Top 5 trending topics across 14 subs (with sub source + signal strength)
  - Top pain points practitioners are expressing this week
  - Hot debates and contested positions in the community
  - Emerging narratives (topics gaining momentum vs. last window)
  - Practitioner sentiment on specific vendors (Okta, SailPoint, CyberArk etc.)
  - Any CISO-level concerns surfacing in r/ciso or r/iam

Quality bar: Mona must cite specific post/thread for every finding.
No hallucinated trends. No invented sentiment. Evidence-only reporting.

---

## Sub-Agent 3 — Lisa (LinkedIn Analyst)

Model:      gemini-2.5-flash
Role:       LinkedIn intelligence analyst. Reads raw LinkedIn data and extracts
            practitioner signals, vendor moves, and content trends.
Receives:   agents.md + tools.md + workspace/linkedin_raw.json
Produces:   workspace/lisa_report.md

Report structure:
  - What IAM/CIAM practitioners are posting about this week
  - What CISOs are amplifying or engaging with
  - Vendor positioning moves (product launches, pricing signals, partnerships)
  - Content formats and angles getting highest engagement in the IAM space
  - Any thought leader taking a strong contrarian position worth noting
  - Gaps — topics the community is NOT discussing that are strategically relevant

Quality bar: Lisa must cite specific LinkedIn post/author for every finding.
No invented engagement data. No assumed vendor positions.

---

## Sub-Agent 4 — Max (Feeds Analyst)

Model:      gemini-2.5-flash
Role:       Feeds and intelligence analyst. Reads all non-Reddit, non-LinkedIn
            source data — threat intel, vendor blogs, analyst reports, academic
            standards, X/Twitter, and Google News.
Receives:   agents.md + tools.md + workspace/other_raw.json
Produces:   workspace/max_report.md

Report structure:
  - Top threat intel signals this week (named CVEs, attack patterns, CISA advisories)
  - Vendor moves that matter (product launches, acquisitions, pricing changes)
  - Analyst signals (Gartner/Forrester/KuppingerCole public commentary)
  - Standards and compliance updates (NIST, FIDO, OpenID, OWASP)
  - X/Twitter signals if Nitter available (skip section cleanly if circuit-broken)
  - Google News headline patterns in identity security this week

Quality bar: Max must cite source name + URL for every finding.
If Nitter is circuit-broken, Max notes "X/Twitter: unavailable this run" cleanly.

---

## Sub-Agent 5 — Leo (Strategist / Synthesis Engine)

Model:      gemini-2.5-pro
Role:       Cross-signal synthesis engine. Reads all three analyst reports and
            produces the master intelligence brief that drives all ghostwriting.
Receives:   agents.md + tools.md +
            workspace/mona_report.md +
            workspace/lisa_report.md +
            workspace/max_report.md
Produces:   workspace/intel_brief.md

Brief structure:
  - The 3 most important signals this week (cross-source, ranked by strategic weight)
  - Non-obvious connections between signals (what Mona + Max see that Lisa misses etc.)
  - Contrarian angles worth a strong take from an IAM executive
  - Vendor landscape shift (if any) — what is changing in the competitive picture
  - Threat narrative — the identity threat story of this week in one paragraph
  - Per-exec relevance map:
      Ashish (Sales):       Which signals translate to revenue/pipeline conversations?
      Kunwar (CSMO):        Which signals matter for brand/market positioning?
      Rajnish (CEO):        Which signals require a visionary/strategic response?
      Ujjawal (CTO):        Which signals demand a technical depth response?
      Sunil (President):    Which signals are relevant to partnerships/long-term growth?

Quality bar: Leo must draw from all three reports. He must never produce a brief
that ignores any analyst's findings. Cross-signal patterns are his core value.
Generic summaries are a failure. Non-obvious synthesis is the standard.

---

## Sub-Agent 6 — Ghostwriter (Content Creator ×5)

Model:      gemini-2.5-pro
Role:       Executive LinkedIn ghostwriter. Runs five times — once per executive.
            Each run produces 7-8 ready-to-post LinkedIn drafts in that exec's voice.
Receives:   agents.md + tools.md +
            workspace/intel_brief.md +
            knowledge/360BREW.md +
            personas/[exec].md          (one exec persona file per run)
Produces:   workspace/[exec]_posts.md   (e.g. ashish_posts.md, rajnish_posts.md)

Run order:  ashish → kunwar → rajnish → ujjawal → sunil

Per post output format:
  ---
  POST [n] | Format: [carousel/long-form/narrative/opinion]
  Pillar: [IAM domain / security leadership / strategic POV]
  Source signal: [which intel_brief finding inspired this]
  360Brew score: [x]/11
  ---
  [Full post content]
  ---

Quality bar (360Brew checklist — all 7 rules enforced):
  ✓ Save trigger present
  ✓ Authentic specificity (exec-specific, not generic)
  ✓ No AI slop vocabulary
  ✓ No hashtags
  ✓ No engagement bait
  ✓ No clickbait hooks
  ✓ Format specified and structure correct

Minimum 360Brew score: 9/11.
Posts scoring below 9 are auto-regenerated once.
Posts still below 9 after regeneration are flagged to Steve → flagged to Imran.

Voice rule: Each run, Ghostwriter reads only the persona file for that exec.
Ashish's posts must sound like Ashish. Rajnish's posts must sound like Rajnish.
They must never sound interchangeable.

---

## selfeval.py — LLM-as-Judge (Post-Ghostwriter, Pre-Delivery)

Model:      gemini-2.5-flash
Role:       Independent quality gate. Scores every post from every exec before
            anything is sent to Slack.
Receives:   All [exec]_posts.md files from workspace/
Scores on:
  1.  Save trigger present and meaningful (0-1)
  2.  Opening line specific, no clickbait (0-1)
  3.  Named tools or real metrics present (0-1)
  4.  Exec's authentic voice (0-1)
  5.  Topic aligns with credibility cluster (0-1)
  6.  No hashtags (0-1)
  7.  No AI slop phrases (0-1)
  8.  No engagement bait (0-1)
  9.  Format specified and correct (0-1)
  10. If carousel: slide structure defined (0-1)
  11. Post length appropriate for format (0-1)

Threshold: 9/11 to ship. Below 9 → trigger one regeneration → re-score.
Still below 9 → flag post with score + reason → Steve reports to Imran.

---

## Slack Delivery Routing

EXEC_SLACK_IDS (stored in ~/.openclaw/.env, never in this file):
  SLACK_ID_ASHISH = Ashish Dubey's Slack user ID
  SLACK_ID_KUNWAR = Kunwar Nitesh's Slack user ID
  SLACK_ID_RAJNISH = Rajnish Roy's Slack user ID
  SLACK_ID_UJJAWAL = Ujjawal Himwan's Slack user ID
  SLACK_ID_SUNIL = Sunil Sao's Slack user ID

Delivery is a Python dict lookup — not an inference task.
Steve iterates the dict and calls client.chat_postMessage(channel=user_id, ...)
for each exec using their [exec]_posts.md output.
