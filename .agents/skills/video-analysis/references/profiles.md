# Output profiles

Use the caller's requested format when one is given.
For whole-video summaries, open with the shared sections below, then organize the takeaways with the profile that fits the video's primary structure.
Answer in the user's language and preserve original labels, UI strings, and numbers.

## Shared opening sections

1. Source context: title, duration, the video's actual scope (for example, a destination-draw teaser vs a full visit-and-rank episode), and findings from the description and pinned or uploader comments (links, updated prompts, deadlines, disclosures).
2. Timeline fact log: continuous `00:00` to end-of-video breakdown weighted by the title, description, chapters, and user question.
   - Collapse low-relevance segments (intro, sponsor read, channel plug, banter, outro) to one line with the time range, role, and source (`[00:00–00:42] Intro and sponsor read (captions)`).
   - Record concrete speech, on-screen actions, UI values, and unresolved visual checks with source tags (`captions`, `whisper`, `OCR`, `frame`) for core segments.

## Profiles by video structure

### catalog

For videos enumerating techniques, compositions, edits, or options (such as "37 camera movements" or "5 styles").

- Group items under the video's categories as a continuous `1..N` numbered list:
  `1. Name (original label): explanation, visual example, [MM:SS](...?t=SEC)`
- Reconcile the item count against the title, chapters, on-screen cards, and timeline log; re-inspect missing windows on mismatch.
- Pass `--expected-count N` to `verify_markdown.py`.

### workflow

For tutorials, builds, and production pipelines.

- Overview and prerequisites: state the target output, exact tool or model versions, and any disclosed sponsorships or external links.
- Steps `1..N`: list sequential stages with exact UI parameters, shortcuts, playback speeds, and timestamp links.
- Prompts and rules: quote on-screen prompts or configuration rules, keeping filming-time and updated description/comment versions separate when they differ.
- Costs and timing: pair every price, credit count, duration, or speed with its plan, unit, and calculation context; mark unshown figures unverified.
- Troubleshooting and omissions: note creator-addressed failure modes and skipped steps.

### teardown

For reverse-engineering, audits, and case studies.

- Direct observations: record what the creator showed on screen with playback times.
- Inferences and evidence: pair claims about another channel or system with the shown evidence and note what remains unverified.
- Criteria and thresholds: enumerate rules, metrics, and decision thresholds with units and context.
- Omissions, source drift, and disclosures: list unshown steps, attributed disagreements across sources, and paid ads, sponsorships, or affiliate links.

### visual-breakdown

For silent, music-driven, or cut-driven visual pieces.

- Frame sequence: list chronological shots or beats with start times (`[MM:SS]`), framing, motion, lighting/color cues, and on-screen labels (this replaces or expands the timeline log when speech is absent).
- Visual techniques: enumerate staging, camera, transition, or typography techniques linked to example timestamps.
- Pass `--media "$VIDEO"` (or `--duration SEC`) to `verify_markdown.py` when no `metadata.json` exists.

## Mixed videos

Keep the primary profile's top-level layout and embed the secondary checklist (for example, a complete `1..N` preset list inside a `workflow` tutorial) in the relevant section.
