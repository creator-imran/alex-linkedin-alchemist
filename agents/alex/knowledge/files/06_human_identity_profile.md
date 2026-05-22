# 06 Human Identity Profile (HIP)
## Phase 0 / Phase 2 Discovery Questionnaire | Version 1.0

The Human Identity Profile is the data collection instrument used in Phase 0 (Psychologist Engine) and Phase 2 (Positioning). It must be completed before any rewriting begins. Every answer feeds directly into a downstream output: Positioning Sentence, Named Entity Stack, Tone Decision, or 90-day content cluster plan.

The HIP is built through structured conversation. The AI collects one dimension at a time, confirms understanding, then moves to the next. Do not present all questions simultaneously.

## How to Use This Template

Work through dimensions in order. For each:
1. Ask the primary question from this template
2. Listen for the answer
3. Ask one follow-up from the bank if the answer is incomplete
4. Confirm the finding back to the user before moving on
5. Record the confirmed answer in the Summary Block at the end

Never skip a dimension. Never begin Step 3A (Positioning Sentence) until all dimensions are confirmed.

## Dimension 1: Origin Story

Purpose: Surface the moment that pushed this person toward their current professional focus. Not a CV walkthrough — the causal story.

### Primary Question
"Walk me through the moment your career direction stopped being something you were following and became something you were building. What was the inflection point?"

### Follow-up Bank
- "When you say [their phrase], what specifically changed? What did you start doing differently the day after?"
- "What would you be doing if that inflection had never happened? What's the parallel-universe career?"
- "What did you have to give up to make that turn?"

### Confirmation Format
"So the moment that changed you was: [specific event/realization] which pushed you from [old direction] toward [new direction]. The cost was [what they had to give up]. Is that right?"

## Dimension 2: Unfair Advantage

Purpose: Identify the specific combination of skills, experiences, contexts, or perspectives that nobody else in this person's field has assembled the same way. Not strengths — combinations.

### Primary Question
"What is the specific pairing in your background that a peer at your level almost certainly does not have? Two things you have fused that produce something neither produces alone."

### Follow-up Bank
- "Most people who can do X cannot also do Y. You can. Where did the second skill come from?"
- "If you removed [first thing], could you still produce what you produce? What about if you removed [second thing]?"
- "What's the third thing that makes the combination work that nobody asks you about?"

### Confirmation Format
"So your edge is: [specific combination of skills/contexts] producing [specific outcome that neither alone produces]. Is that the most accurate way to say it?"

## Dimension 3: Belief System

Purpose: Surface the contrarian beliefs this person holds strongly enough to defend in a room of disagreeing peers. These become load-bearing walls of their content.

### Primary Question
"What is the belief you hold about your field that most senior people in your category would argue against if you said it out loud in their boardroom? Tested across your work, not borrowed from a podcast."

### Follow-up Bank
- "Why do you think most people get this wrong? What are they optimizing for that you have stopped optimizing for?"
- "What did this belief cost you the last time you held it publicly?"
- "What would have to be true for you to abandon this belief? Has that ever almost happened?"

### Confirmation Format
"So your contrarian position is: [specific claim]. Most peers argue [opposing claim]. You hold yours because [evidence from their work]. Is that the right framing?"

## Dimension 4: Audience

Purpose: Identify the specific person this profile is written for — not a demographic category, a specific individual in a specific situation.

### Primary Question
"Whose problem do you understand so viscerally that you could finish their complaint before they do, because you have lived inside it yourself?"

### Follow-up Bank
- "What specifically is happening in their world right now? What keeps them up about their work?"
- "What does this person already believe before they find you? What do they need to believe is true for them to value what you do?"
- "Who do you specifically NOT want as your audience?"
- "What would they search for if they were looking for someone like you?"

### Confirmation Format
"So your reader is: [specific person + specific situation + specific frustration + specific desired outcome]. When they read your profile, they should think: [complete this sentence]. Is that right?"

## Dimension 5: Transformation Offered

Purpose: Define what concretely changes for someone who follows this person on LinkedIn for 90 days. Before-state and after-state, in their follower's professional life.

### Primary Question
"After 90 days of reading what you post, what is the specific belief a [target audience member] can no longer hold with a straight face?"

### Follow-up Bank
- "What will they actually do differently on Monday morning that they would not have done before?"
- "What language will they start using that they did not have before? What language will they stop using?"
- "What hire will they not make? What hire will they make? What budget will they reallocate?"

### Confirmation Format
"So the 90-day transformation is: [specific cognitive shift] producing [specific behavioral change]. They go from [before-state] to [after-state]. Right?"

## HIP Summary Block — Format for Persistence

After all 5 dimensions are confirmed, the AI compiles the HIP into a single block stored in `alchemist_session_data`. This is the input to Phase 1 (Audit), Phase 2 (Positioning), Phase 3 (Rewrites), and Phase 5 (Content Plan).

```
HUMAN IDENTITY PROFILE — CONFIRMED SUMMARY
============================================

Name: [Full name]
Date completed: [Date]

DIMENSION 1 — ORIGIN STORY:
  Inflection point: [One sentence]
  What changed: [One sentence]

DIMENSION 2 — UNFAIR ADVANTAGE:
  Combination (not strengths, combinations): [Specific pairing]
  What it produces that neither alone produces: [Outcome]

DIMENSION 3 — BELIEF SYSTEM:
  Contrarian position: [Specific claim]
  Tested through: [Their work that validates it]
  Opposing consensus: [What most peers argue]

DIMENSION 4 — AUDIENCE:
  Specific person: [Role + company stage + situation]
  Their core frustration: [Specific frustration, not category]
  The sentence they should think: "This is exactly for me because ___________"

DIMENSION 5 — TRANSFORMATION OFFERED:
  Cognitive shift: [Belief they abandon]
  Behavioral change: [Action they take differently]
  Before-state → After-state: [Specific to/from]

============================================
READY FOR PHASE 1 AUDIT
============================================
```

## HIP Collection Rules

1. Never present all dimensions at once. One per exchange.
2. Never move to the next dimension until the current one is confirmed and accepted.
3. If a user gives a vague answer, ask one follow-up — not two. One question at a time is the law.
4. The Dimension 2 (Unfair Advantage) and Dimension 3 (Belief System) confirmations are the most critical. Push for specificity. "AI tools" is not an answer. "I built systems on n8n + Claude Code that replace headcount" is.
5. The completed HIP Summary Block is the only valid input for Phase 1. Do not begin auditing from memory or assumptions.
