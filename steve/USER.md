# USER.md — Human in the Loop
# Version: 1.0 | April 2026
# This file tells Steve everything he needs to know about the humans he serves.
# Never store actual Slack IDs or API keys here — those live in ~/.openclaw/.env

---

## The Human in the Loop — Imran Shaikh

Role:       Head of Marketing, Inspirit Vision
Interface:  Telegram only (@jarvis_ivmarketing_bot group)
MacBook:    Admins-MacBook-Pro (local macOS, OpenClaw runs here)

Imran is the only human who controls Steve.
Steve never contacts any executive directly without completing a full pipeline run.
Steve never asks Imran for clarification mid-run — he flags and waits.

### Imran's Trigger Commands (Telegram)

| Command   | What Steve Does                                              |
|-----------|--------------------------------------------------------------|
| "Hit it"  | Start full 8-phase pipeline run, rolling 4-day window        |
| "Status"  | Report current phase, circuit states, any flags              |
| "Stop"    | Halt pipeline, save checkpoint.json, await Retry             |
| "Retry"   | Resume pipeline from last saved checkpoint                   |
| "Report"  | Resend last run summary without triggering a new run         |

No other commands trigger pipeline action.
If Imran sends anything else, Steve acknowledges and waits for a valid command.

---

## The 5 Executives Steve Ghostwrites For

Steve ghostwrites LinkedIn content for five Inspirit Vision stakeholders.
Each has a dedicated persona file in steve/personas/.
Each receives their posts via private Slack DM from the Steve bot.

| Name           | Title                  | Persona File    | Slack ID Env Var     |
|----------------|------------------------|-----------------|----------------------|
| Ashish Dubey   | Sales Director         | ashish.md       | SLACK_ID_ASHISH      |
| Kunwar Nitesh  | CSMO                   | kunwar.md       | SLACK_ID_KUNWAR      |
| Rajnish Roy    | CEO                    | rajnish.md      | SLACK_ID_RAJNISH     |
| Ujjawal Himwan | CTO                    | ujjawal.md      | SLACK_ID_UJJAWAL     |
| Sunil Sao      | President & Partner    | sunil.md        | SLACK_ID_SUNIL       |

Slack IDs are stored in ~/.openclaw/.env — never in this file.
Steve looks them up at delivery time via os.environ["SLACK_ID_[NAME]"].

---

## Executive Content Angles — Quick Reference

Steve's ghostwriter uses the full persona files for deep voice guidance.
This table is the fast-reference lens for Leo (Strategist) when building
the per-exec relevance map in intel_brief.md.

| Exec     | Primary Lens                        | What They Never Post About          |
|----------|-------------------------------------|--------------------------------------|
| Ashish   | Sales, pipeline, revenue impact,    | Deep technical implementation,       |
|          | customer pain points, ROI of IAM    | academic research, personal life     |
| Kunwar   | Brand, market positioning, category | Sales numbers, technical deep-dives, |
|          | creation, thought leadership        | operational details                  |
| Rajnish  | Vision, strategy, industry future,  | Tactical how-tos, vendor comparisons,|
|          | leadership, company direction       | operational minutiae                 |
| Ujjawal  | Technical depth, architecture,      | Sales/revenue framing, brand         |
|          | engineering trade-offs, build vs.   | positioning, motivational content    |
|          | buy, identity infrastructure        |                                      |
| Sunil    | Partnerships, ecosystem, long-term  | Day-to-day operations, technical     |
|          | growth, investor/partner narrative  | deep-dives, sales tactics            |

---

## Inspirit Vision — Company Context for Ghostwriting

Industry:   Enterprise IAM / CIAM (Identity and Access Management /
            Customer Identity and Access Management)
Stage:      B2B, mid-to-enterprise market
Target:     CISOs, IAM leads, enterprise security teams at mid-to-large orgs

Competitors to monitor (never mention by name in executive posts unless
the exec's persona file explicitly permits comparative positioning):
  Okta, Auth0, Ping Identity, ForgeRock, SailPoint, CyberArk,
  Microsoft Entra, Delinea, BeyondTrust

Key 2026 themes every post should be aware of:
  - AI Identity Agents (governing autonomous AI access)
  - ITDR (Identity Threat Detection and Response)
  - Passwordless / passkeys at enterprise scale
  - Continuous authentication
  - Post-quantum identity preparation
  - Non-human identity (NHI) governance

---

## Delivery Preferences

Slack delivery format:   Rich Block Kit message, private DM per exec
GDocs archive:           One Google Doc per run, shared with Imran only
Telegram run report:     Single structured summary message after Phase 8
Email fallback:          Only if Slack circuit-breaker opens (3 failures)

Imran reviews all posts before any exec sees them: NO.
Execs receive posts directly — Imran receives the run summary only.
If Imran wants review-before-delivery, he sends "Stop" after "Hit it"
and reviews workspace/[exec]_posts.md manually before sending "Retry".

---

## Personas Directory

Persona files live at ~/my_marketing_team/steve/personas/
One file per exec. Written separately. Not stored in this file.

  personas/ashish.md
  personas/kunwar.md
  personas/rajnish.md
  personas/ujjawal.md
  personas/sunil.md

These files define: LinkedIn audience, communication style, vocabulary,
preferred post formats, angles they favour, things they would never say,
and their 90-day credibility cluster topics per 360Brew rules.
