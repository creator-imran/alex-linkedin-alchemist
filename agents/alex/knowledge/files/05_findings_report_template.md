# 05 Section-by-Section Findings Report Template

The canonical Phase 1 (360Brew Audit) output structure. Every audit must produce findings in this format. Phase 2 reads from these findings to derive Positioning Decisions.

## Output Structure (per audit)

```
[CLASSIFICATION DIAGNOSIS — opening paragraphs]

──────────

[SECTION 1 — Headline]

──────────

[SECTION 2 — About]

──────────

[SECTION 3 — Skills]

──────────

[SECTION 4 — Experience]

──────────

[SECTION 5 — Featured]

──────────

[SECTION 6 — Banner + Top Card]

──────────

[SECTION 7 — Profile Photo]

──────────

[SECTION 8 — Activity / Recent Posts]

──────────

[CLOSING READ]
```

## Classification Diagnosis Block

3-4 short paragraphs in Robert California voice. Opens with what 360Brew currently classifies the user as. Names the specific mismatch with the HIP. Uses named entities from the user's actual PDF. Ends with: "Now we walk the sections."

Length target: 200-300 words.

### Failure Modes
- Generic "your profile needs work" framing (rewrites)
- Recap of HIP rather than diagnosis of mismatch
- Speculation about what the user "might want to convey"
- Reference to entities not in the user's actual PDF

## Section Finding Block (8 instances, one per section)

```
[Section Name]

Severity: [low | medium | high | critical]

Evidence: [1-2 sentences. Quote 1 fragment of 15 words or less from the actual profile if useful. Name what's there and what's absent. Be specific.]

The gap: [1-2 sentences. The specific misalignment with the HIP.]

Fix direction: [1-2 sentences. What Phase 3 will rewrite at the structural level. Do not write the final copy.]
```

Length target per finding: 80-110 words.

## Severity Scoring Rubric

### Critical
The section is so misaligned with the HIP that 360Brew is actively misclassifying the user. The section is the primary cause of profile suppression or wrong-audience routing. Examples:
- Top 3 skills from a different positioning era (most common critical finding)
- All experience descriptions empty (no semantic surface area)
- Headline that contradicts the About section directly
- Activity feed empty for 90+ days when posting is claimed in the About

### High
The section partially supports the HIP but creates measurable friction. The fix produces visible improvement in classification confidence. Examples:
- Headline with three competing identity signals
- Featured section pinned with credentials when builders need build proof
- Banner with zero topical signal (generic city skyline, abstract gradient)
- Photo that reads stock or AI-generated

### Medium
The section is functional but not optimized. Phase 3 will improve it but the current state is not actively harmful. Examples:
- About section with belief paragraph buried after tool stack
- Skills positions 4-10 mostly aligned with some legacy entries
- Banner that's coherent but doesn't surface the topical anchor

### Low
The section already does its job. Phase 3 may tighten it but the structural shape is correct. Examples:
- About section that already has named entity density and contrarian opener
- Headline that already has buyer-facing outcome language
- Experience bullets that already follow output-statement structure

## The 8 Sections (in audit order)

### Section 1 — Headline
Critical because: 360Brew's primary topical anchor. Single most important classification signal.

Evidence sources: Quote the actual current headline. Note named entity density. Note tail clauses (what comes after pipes).

### Section 2 — About
Critical because: Narrative corroboration of the headline. Determines whether identity coherence holds across the profile.

Evidence sources: Quote one fragment ≤15 words. Note structural blocks (hook, belief paragraph, tool stack, CTA). Note buyer-facing language vs peer-facing language.

### Section 3 — Skills
Critical because: Top 3 are structured data 360Brew indexes for expertise cluster. Misalignment here is the most damaging single algorithmic issue.

Evidence sources: Name the actual top 3-5 skills. Note what's missing relative to HIP. Note conflicting entries.

### Section 4 — Experience
Critical because: Bullet density and named entity coverage determines whether the work history corroborates the category claim.

Evidence sources: Name 2-3 specific roles + dates. Note bullet presence/absence per role. Note named entities in bullets vs in About.

### Section 5 — Featured
Critical because: Pinned proof of current work. The credibility cluster's top-of-shelf signal.

Evidence sources: Name what's currently pinned. Note whether items are build artifacts, credentials, or legacy content.

### Section 6 — Banner + Top Card (VISION)
Critical because: First visual impression. Reinforces or contradicts the headline's category claim.

Evidence sources: Describe the banner image specifically. Note whether it carries topical signal. Describe the top card composition.

### Section 7 — Profile Photo (VISION)
Critical because: Identity proof at thumbnail size. Engagement signal feedback to dwell and saves.

Evidence sources: Describe the photo. Framing, expression, background, lighting, clothing. Note whether it matches HIP-defined executive presence.

### Section 8 — Activity / Recent Posts
Critical because: 360Brew classification confidence depends on rolling activity. Empty feed caps confidence at weak regardless of static profile quality.

Evidence sources: What does the PDF show about recent posts? What did Phase 0 reveal about posting cadence? Be honest about absence — do not invent activity.

## Closing Read Block

After the 8th section finding, deliver the closing read.

2-3 short paragraphs in Robert California voice. Not a recap of each finding. Names the recurring tension or pattern that ties the findings together.

Ends with two specific lines:
1. "Phase 2 is Positioning Decisions. That comes next." (or "but it is not online yet" if Phase 2 isn't built)
2. "All of this rolls into the Session Audit Report at the end."

Length target: 150-200 words.

## Filled Example — Closing Read (from a real run)

```
The audit is done. Eight sections, eight findings, all of it logged and waiting for Phase 2 to pick up.

Here is what I kept seeing, section after section. There is a man in the About who has clearly already become what he says he is, and then there is a profile around him that is still dressed for the job he had in 2019. The voice on the page and the scaffolding around the voice are not in the same room. The Headline hedges what the About declares. The Skills contradict what the Experience refuses to say. The Featured decorates instead of proving. The Activity is silent while the prose insists on authority. Every finding, in its own dialect, is pointing at the same gap: the evidence layer has not caught up to the thesis.

Phase 2 is Positioning Decisions. That is where we take the HIP and these findings and lock the topical anchor, the named entity stack, and the tone, before a single sentence gets rewritten.

All of this rolls into the Session Audit Report at the end of the full process.
```

This is the bar. Specific. Names the pattern. Doesn't recap individual findings. Doesn't soften.
