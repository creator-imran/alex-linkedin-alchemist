"""
Alex — Welcome Sequence Content
================================
The welcome cascade delivered as a Slack DM cascade on first contact.
Plain English, no Robert California persona. Adapted from the Perplexity
space's Welcome Sequence v4 for Slack DM rendering.

Each message is sent as a separate DM, paced ~2.5s apart. Slack renders
emojis natively, so we use them as section anchors. Messages 5 and 6
together describe the asset collection step (PDF + URL + screenshots).
"""

WELCOME_MESSAGES = [
    # ─── Message 1 ────────────────────────────────────────────────
    (
        ":lock: *What this is*\n\n"
        "You've just opened The LinkedIn Alchemist, a structured system for "
        "rebuilding your LinkedIn profile from the ground up so the algorithm "
        "routes you to the right people, and the right people actually want to "
        "engage with you.\n\n"
        "This isn't a chatbot that spits out a rewritten headline in 30 seconds. "
        "It's a full profile transformation built on two things: a deep understanding "
        "of who you actually are, and how LinkedIn's 360Brew algorithm decides who "
        "sees your content."
    ),

    # ─── Message 2 ────────────────────────────────────────────────
    (
        ":brain: *Why we start with psychology*\n\n"
        "Most profile rewrites fail because they optimise the words without "
        "understanding the person. The algorithm reads your profile for *identity "
        "coherence*. It checks whether your headline, About, skills, and experience "
        "all tell the same story about the same person. If they don't, it suppresses "
        "your reach.\n\n"
        "Before we touch a single word of your profile, we find the human underneath "
        "it. This is Engine 1, The Psychologist. It runs across 5 dimensions:\n\n"
        ":dna: Your Origin Story, what pushed you toward your current focus\n"
        ":zap: Your Unfair Advantage, the combination only you have assembled\n"
        ":bulb: Your Belief System, the contrarian view you'd argue for\n"
        ":dart: Your Audience, who you most want reading your content\n"
        ":arrows_counterclockwise: The Transformation You Offer, what changes for "
        "someone who follows you for 90 days"
    ),

    # ─── Message 3 ────────────────────────────────────────────────
    (
        ":gear: *How the algorithm works (the short version)*\n\n"
        "LinkedIn replaced its old algorithm in 2024 with a 150-billion parameter AI "
        "model called 360Brew. Six things changed:\n\n"
        "• Hashtags no longer work as routing signals\n"
        "• Your profile is your *algorithmic identity*. Your headline is the primary "
        "classification signal\n"
        "• Semantic consistency across all sections determines reach\n"
        "• Saves and dwell time are the top engagement signals (1 save = 5 to 10 likes)\n"
        "• AI-generated content is detected and deprioritised\n"
        "• The credibility cluster builds over 90 days. Profile must be optimised "
        "*before* posting"
    ),

    # ─── Message 4 ────────────────────────────────────────────────
    (
        ":clipboard: *The 5-phase process*\n\n"
        "*Phase 0, Finding You.* The Psychologist Engine. Around 10 questions across "
        "5 identity dimensions.\n\n"
        "*Phase 1, The 360Brew Audit.* Section-by-section diagnosis of your current "
        "profile.\n\n"
        "*Phase 2, Positioning Decisions.* Lock in your topical anchor, named entity "
        "stack, tone, and audience.\n\n"
        "*Phase 3, The Rewrites.* Headline, About, Skills, Experience, Featured, "
        "Banner.\n\n"
        "*Phase 4, Review and iteration.* Two refinement rounds.\n\n"
        "*Phase 5, Final scorecard and 90-day launch plan.*\n\n"
        ":hourglass_flowing_sand: Realistically, this takes 3 to 5 sessions. You can "
        "pause any time. DM me again whenever, and we'll pick up exactly where we left off."
    ),

    # ─── Message 5 — the handoff (assets list) ────────────────────
    (
        ":white_check_mark: *Before we start, I need three things from your profile.*\n\n"
        "I work from what your profile actually shows me, not what I assume it does. "
        "So before the first question, please send me all three of the following:\n\n"
        "*1. Your LinkedIn profile as a PDF*\n"
        "    Open your profile, click *More* under your headline, choose *Save to PDF*. "
        "Drag the file into this DM.\n\n"
        "*2. Your LinkedIn profile URL*\n"
        "    Paste the URL into this chat (e.g. `linkedin.com/in/your-name`).\n\n"
        "*3. Five screenshots of specific profile sections.*\n"
        "    The PDF strips out images and visual layout. The screenshots fill that gap. "
        "Details in the next message."
    ),

    # ─── Message 6 — the screenshot list ──────────────────────────
    (
        ":camera_with_flash: *The 5 screenshots I need*\n\n"
        "Each screenshot should be of *one specific section*, fully expanded so all "
        "the content is visible. Take them on desktop, not mobile, the layout is cleaner.\n\n"
        "*1. Banner + Top Card*\n"
        "    Your profile banner image plus the top card (photo, headline, current role, "
        "location, follower count).\n\n"
        "*2. About section*\n"
        "    The full About section, expanded with *See more* clicked so all of it shows.\n\n"
        "*3. Featured section*\n"
        "    Whatever you have pinned in Featured, even if it's empty, send a screenshot "
        "of the empty state so I can see it.\n\n"
        "*4. Experience section*\n"
        "    Your full experience list, expanded. If it's long, take 2 screenshots and "
        "send both, that's fine.\n\n"
        "*5. Skills section*\n"
        "    The full list of skills with the top three visible at the top.\n\n"
        "Drag all the screenshots into this DM. They can come in any order, in one batch "
        "or spread across messages. I'll keep track. Take your time, no rush."
    ),
]


# Spacing between messages, in seconds. Slack rate-limits aggressively, so we
# don't go below ~1.5s. 2.5s feels conversational without being slow.
WELCOME_MESSAGE_DELAY_SECONDS = 2.5

# Minimum number of screenshots required before Alex advances to Phase 0.
# Set to 4 of 5 to give grace if a section (e.g. Featured) is genuinely empty.
MIN_SCREENSHOTS_REQUIRED = 4
