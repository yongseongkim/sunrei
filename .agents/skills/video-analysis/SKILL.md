---
name: video-analysis
description: Analyze YouTube or local videos with captions, speech, and frames. Use for summaries, scene questions, or timestamped evidence that another task can reuse.
---

# Video analysis

Use the user's question to set the scope.
Cover the whole video for a summary, or the relevant scene and its context for a specific question.
Follow the caller's output format and retention policy.
Answer in the user's language and preserve source wording.

## Build the timeline

Reuse media, metadata, tracks, and reviews for the same video ID and version.
For a scene question, use chapters and captions to locate candidate times first.
Run Whisper for missing speech or inspect images and OCR (Optical Character Recognition) where the question depends on the screen.
For a whole-video summary, cover the full timeline, including silent sections.
Collect each needed track independently and keep the originals.
See [collection](references/collection.md) for the working directory, inputs, and commands.

- Compare manual caption windows against auto-generated captions or Whisper before concluding a gap has no speech; manual subtitles often omit embedded clips or demos.
- When captions already cover speech and media is needed only for visual checks, prefer a video-only 720p stream.
- Inspect the description and pinned or uploader comments for updated prompts, external links, deadlines, and sponsorship or affiliate disclosures.

Reuse `evidence_timeline.json` when its video ID and input fingerprint match.
To rebuild it, set `SKILL` to this skill's absolute path and `RUN` to the video's working directory.

```sh
python3 "$SKILL/scripts/video_evidence.py" "$RUN" --video-id "$VIDEO_ID"
```

Check `sources` for missing, empty, failed, or duplicate tracks.
For long timelines, read the relevant time windows in batches.
In working notes, group consecutive samples with identical OCR text in the same position.
Cite their original event indices and sample times.
When OCR reads an unchanged screen differently in every sample, as with handwriting or low-resolution media, search OCR for the names and numbers you need and inspect frames at those times (see [collection](references/collection.md#existing-inputs)).
Keep gaps and layout changes visible.
`durationSeconds` is the latest end time among the text events, or zero when there are none.
Compare it with the media duration and inspect gaps when the answer depends on silent action.

## Log timeline facts

Before synthesizing, record source context and a continuous chronological fact log from `00:00` to the end of the video so reviewers can check for omissions or errors.

- Start with the title, duration, and relevant findings from the description and pinned or uploader comments.
- Split the timeline on changes in topic or action and weight detail by the title, description, chapters, and user question:
  - Collapse low-relevance segments (intros, sponsor reads, channel plugs, banter, outros) to one line with the time range, role, and source, such as `[00:00–00:42] Intro and sponsor read (captions)`.
  - For core segments (cataloged items, demonstrations, UI parameters, prompts, numbers, or claims relevant to the question), record what was said and shown with source tags (`captions`, `whisper`, `OCR`, `frame`) and mark unresolved visual checks.
- Check unfamiliar names in Whisper against nearby speech, captions, and on-screen text.
  When a creator's reply names something in a timestamped viewer question, cite both texts and links.
  Use `null` for an unknown scene time, including description-only mentions.
  Comment posting dates are separate from playback time.
  Reserve zero for evidence at the start.
- When several people speak and the tracks carry no speaker labels, attribute a statement to a person only when the speech or a frame shows who said it; otherwise record it as speaker-unresolved.
- Compare OCR `boundingBox` values across frames.
  Changing text in a stable area that follows speech suggests embedded captions.
  Reassess when the layout changes.
  Captions repeating speech can confirm the wording but count as one claim.

## Inspect video frames

If the tracks answer the question, cite them.
For ambiguous text, conflicting numbers, unspoken action, or visual checks marked during timeline logging, name the question and choose the relevant times.
Do not rely on captions alone for:

1. Model or version names, UI parameters, credits, playback speeds, or font names.
2. Deictic cues ("as shown here", "select option 1", "set it like this").
3. Music-only or sparse-speech segments carrying on-screen title cards or labels.
4. On-screen prompt text, code blocks, comparison tables, slides, or highlighted viewer comments, superchats, and lower-third cards carrying shop, product, or price details.
5. Suspected ASR (Automatic Speech Recognition) garbling of proper nouns or truncated numbers.

For catalog, montage, or silent videos, inspect in two stages.
First tile sampled frames into contact sheets with `contact_sheet.py`: use `--scene-threshold 0.35` (default `--offset 2.5`, clamped to the clip midpoint for shorter clips) for cut-driven edits, or switch to `--interval` or chapter-based `--at` times for slide decks and screen recordings whose transitions stay below `0.35`.

```sh
python3 "$SKILL/scripts/contact_sheet.py" "$VIDEO" --scene-threshold 0.35 \
  --offset 2.5 --cols 2 --rows 5 --out "$RUN/visual"
```

Then extract source-resolution frames, with optional normalized `--crop x,y,width,height` (`0..1` from top-left, matching OCR `boundingBox`), only where small UI text, dense prompts, or fast changes need verification:

```sh
python3 "$SKILL/scripts/inspect_frames.py" "$VIDEO" --at 378 380 382 \
  --question 'Which value changes, and when?' --out "$RUN/visual"
```

Open the images with an image viewer.
Compare adjacent frames for motion, sample closer around fast changes, and zoom at source resolution for small labels.
Even a static shot can contain a UI change.
Fold verified observations back into the timeline fact log, cite the actual frame time from `frames.json` or `sheets.json`, and preserve signs, decimals, and units.
Tag a fact `frame` only at a time whose image you opened; text read only from OCR keeps the `OCR` tag.
Distinguish what you saw from what you inferred.
Mark anything unreadable or unavailable as unverified.

## Synthesize from facts

Build structured takeaways strictly from the verified timeline fact log, metadata, and comments.

- Match the evidence to the claim.
  A shop sign establishes visibility.
  A visit or recommendation needs supporting action, speech, or creator commentary.
- Enumerate cataloged items (techniques, compositions, steps, rules, options) individually as numbered entries (`1. Name (original label): explanation, visual example, [MM:SS]`) grouped under the video's categories rather than collapsing them into prose.
  Check the count against the title, chapters, or on-screen cards, and re-inspect missing windows on mismatch.
- Keep source drift explicit when speech, on-screen UI, the description, and pinned comments disagree (such as spoken vs actual button labels, filming-time vs updated prompts, or prompts behind a pinned external link).
  Record both and attribute each source.
- Separate direct demonstrations, inferences about another channel (with their evidence), skipped steps, and disclosed sponsorships, paid ads, or affiliate links.
- Pair costs, credit counts, durations, and speeds with their plan, unit, and calculation context.
  Never fill in unverified numbers.

## Return and audit

For a direct scene question, give the answer and cite the scene's playback time and link when available.
For whole-video summaries without a caller-defined template, follow the shared opening sections and matching profile (`catalog`, `workflow`, `teardown`, or `visual-breakdown`) in [profiles](references/profiles.md).

Before returning a Markdown summary, cross-check the synthesis against the timeline fact log for missed items or drifted numbers, then run `verify_markdown.py` to check `[MM:SS](...?t=SEC)` / `[H:MM:SS](...?t=SEC)` math, `SEC <= duration`, and numbered list continuity:

```sh
python3 "$SKILL/scripts/verify_markdown.py" "$SUMMARY_MD" --metadata "$RUN/metadata.json"
# Add --expected-count N for a declared 1..N catalog list, or pass --media "$VIDEO" / --duration SEC.
```

For reuse, write `analysis.json` in a purpose-specific directory using the [example and field names](references/analysis.json).
Each analysis references the shared timeline.

- Include `videoId`, `purpose`, `timelineFingerprint` (the timeline's `inputFingerprint`), and `coverage` (scope, track status, gaps).
- Each entry in `sections[]` carries `startSeconds`, `endSeconds`, `summary`, and `evidence`.
  Cite a file and event index, a comment link, or an actual frame time.
- In `visualChecks[]`, record the question, source time, observations, and unresolved details.
  Keep the original video link and time if the caller discards local media.
- Use `findings[]` for conclusions and their evidence.
  Identify the action or statement supporting each inference.
  Leave downstream review and storage to the caller.
