# YouTube Renewal

The renewal command checks registered playlists for new videos, extracts location
candidates, and stores everything in the Sunrei DB through the admin YouTube
API (`/admin/youtube/*`). Shared HTTP, SOPS secret loading, atomic JSON I/O,
and Google Places matching guards live in `.claude/scripts/common/`.
Candidates become Sunrei spots only when an admin
approves them, so the command never changes a Sunrei itself.

Because all state lives behind the API, the command runs on any machine that
reaches it. `SUNREI_API_URL` selects the server; it defaults to production
(`https://sunrei-api.yongseongkimm.com`).

## Video analysis skill

The collector and the interactive Sunrei skills use the vendored `video-analysis`
skill at `.agents/skills/video-analysis/` (from `yongseongkim/agent-plugins`,
currently v1.1.1; `.claude/skills` symlinks to `.agents/skills`). No external
plugin installation is required to run the collector or tests.

From the Sunrei repository root, `python3 .claude/scripts/youtube/video_analysis_plugin.py`
prints the active skill directory. To test an unreleased local checkout or plugin
without replacing the vendored copy, set `SUNREI_VIDEO_ANALYSIS_PLUGIN` to either
a plugin root containing `plugin.json` or a `video-analysis` skill directory.

Do not edit `.agents/skills/video-analysis/` directly. To upgrade it from a local
`agent-plugins` checkout, replace the folder with `plugins/video-analysis/skills/video-analysis/`
(or remove the old folder and run `python3 /path/to/agent-plugins/install.py --project . --agent codex`),
then run `python3 -m unittest discover -s .claude/scripts/youtube/tests` before committing.

## Workflow

The vendored `video-analysis` skill collects speech and full-frame OCR tracks
(`transcribe.py` with `mlx-whisper` + `ocr.swift` with Apple Vision on a single
`yt-dlp` download, cleaning up temporary media afterward; set
`evidence.whisperModel` to `mlx-community/whisper-large-v3-turbo` when trading
some accuracy for faster transcription over the default
`mlx-community/whisper-large-v3-mlx`, or set `evidence.backend: "legacy"` to
fall back to `openai-whisper` and `easyocr`) and builds the timeline. Captions
are fetched independently so subtitle HTTP 429 errors or PO (Proof of Origin)
token discards never abort media download. When `yt-dlp` is not installed
globally, the collector runs `yt-dlp[default]` via `uv`, and retries
non-members-only `"Sign in to confirm you're not a bot"` challenges once through
`youtube:player_client=mweb` (adding `--js-runtimes node` when `deno` is absent). Each headless extraction window receives the
vendored `SKILL.md` instructions, Sunrei's candidate schema and place-selection
rules, and OCR-compacted window events (`compact_ocr_events`) so repeated
watermarks and static captions do not bloat long-video prompts. The interactive
reviewer uses the same skill to inspect frames in two stages (`contact_sheet.py`
for cut/interval overview sheets and `inspect_frames.py --crop` for
source-resolution regions matching OCR `boundingBox`), structure standalone
summaries with `references/profiles.md`, and audit Markdown timestamp links and
numbered lists with `verify_markdown.py`.
Existing Sunrei review files take precedence over portable inputs
(`captions.vtt`, `asr.json`, `ocr.jsonl`). The scheduled collector still uses
its per-track retries, transcript decisions and stage store. Interactive review
can reuse the same timeline for a particular scene; the [handoff](../../../.agents/skills/youtube-extract-locations/references/source-evidence.md#reuse-a-video-analysis)
describes how to check the analysis fingerprint and original evidence.

1. List the playlists with `syncEnabled` from the API.
2. Fetch each playlist and its video details from the YouTube Data API.
3. Send the current video list to `PUT /admin/youtube/playlists/{id}/videos`.
   The server records new videos as `PENDING`, marks missing ones as removed,
   and returns the videos waiting for processing (`PENDING`, then `FAILED`).
4. For each pending video, up to `--max-videos` per run:
   - set it to `PROCESSING` and attempt captions, Whisper, and video OCR;
   - store each usable source as a `CAPTIONS`, `WHISPER`, or `OCR` text and
     record each failed source as an attempt;
   - when no source is usable and the audio and video downloads were refused
     as members-only, set the video to `SKIPPED` and stop; a caption block
     alone does not stop the video, because Whisper and OCR continue;
   - fetch creator comments, verifying the video's owner channel ID rather
     than the playlist owner or display name; record pagination/coverage;
   - review the primary transcript and store `TRANSCRIPT_REVIEWED` and
     `TRANSCRIPT_REVIEW`;
   - merge the sources into one timestamp-ordered timeline and store it as
     `TIMELINE`;
   - extract location candidates with the shared rules in
     `prompts/extract_locations.md`, including verified creator comments;
   - resolve each candidate's name, area and distinguishing premises from
     cited original evidence before querying Places; uncertain identities
     stay held without a query;
   - compare the raw Places response against the ready identity, then store
     the extraction run, comments, phase artifacts and candidate proposals;
   - set the video to `REVIEW_PENDING`, or `COMPLETED` when no candidate was
     found.
5. A failure sets the video to `FAILED` with the stage and error, and a later
   run retries it.

Codex (Python SDK) runs the agents first; when it fails, for example on a usage
limit or unsupported model, Claude Code (`claude -p`) runs the same prompt and
schema. `STRUCTURED_AGENTS` changes the order, and `CODEX_MODEL`, `CLAUDE_MODEL`,
`STRUCTURED_AGENT_MODEL`, or `defaults.extractionModel` in
`.claude/config/youtube-renewal.json` overrides the model explicitly.

Intermediate files are cached under `$SUNREI_YOUTUBE_AUTOMATION_ROOT/runs/{videoId}`.
`stage-store/manifest.json` points to immutable attempts, with input, policy,
code and output hashes. Reuse requires valid hashes; changes invalidate the
affected window/candidate and downstream judgments. Conventional output files
are rebuilt from accepted attempts. Transcript chunks validate their own
prompt/schema/source hashes and retain old decisions as history.

Candidates receive UUIDs from original scene/source anchors, never their name,
array position or Google ID. Ambiguous shared anchors receive new held IDs
with registry lineage, so reordering cannot transfer another venue's decision.
Artifacts remain locally after success; the exported snapshot and creator
comments are also in the DB run's `rawOutput`. Remove local caches only after
verifying those remote records; they are not a playlist registry.

Renewal reconciles text and successful-run writes through fresh video-detail
GETs before POST and after uncertain responses. An acknowledged export receipt
lets a retry finish the status update without reimporting candidates or
overwriting intervening admin decisions. Committed runs acquire an exclusive
local lock (`common.atomic_io.acquire_lock`) to prevent overlapping runs on the
same machine. Run one collector host at a time.
A video left `PROCESSING` by an interrupted run is reset to `FAILED` after
`--stale-hours` (default 24).

## Video States

| From | To | When |
| --- | --- | --- |
| new in the playlist | `PENDING` | the sync finds a video that is not stored yet |
| current at registration | `SKIPPED` | `youtube_playlists.py add` with the default `--baseline all` |
| `PENDING`, `FAILED` | `PROCESSING` | a committed run picks the video up |
| `PROCESSING` | `REVIEW_PENDING` | candidates were stored and wait for review |
| `PROCESSING` | `COMPLETED` | the extraction found no candidate |
| `PROCESSING` | `SKIPPED` | no source was usable and the downloads were refused as members-only |
| `PROCESSING` | `FAILED` | any other error; the stage and error are recorded and the next run retries |
| `PROCESSING`, stale | `FAILED` | untouched for longer than `--stale-hours` |
| `REVIEW_PENDING` | `COMPLETED` | no candidate is pending any more |

`SKIPPED` videos are never retried. A members-only video that an earlier run
left `FAILED` is detected on its retry and becomes `SKIPPED`. Until a candidate
is approved, nothing in this table changes a Sunrei.

## Playlists

Register a playlist with the Sunrei that approved places go to. By default its
current videos are recorded as `SKIPPED`, so only videos added later are
processed; `--baseline none` queues every current video.
`--disabled` keeps it out of periodic runs. `syncEnabled` only selects the
playlists a run without `--playlist` processes.

```bash
uv run python .claude/scripts/youtube/youtube_playlists.py list
uv run python .claude/scripts/youtube/youtube_playlists.py add PLAYLIST_ID --sunrei SUNREI_ID
uv run python .claude/scripts/youtube/youtube_playlists.py update PLAYLIST_ID --disable
```

## Commands

Show new and pending videos without changing anything:

```bash
uv run python .claude/scripts/youtube/renew_playlists.py
```

Process at most one pending video, optionally from a specific playlist:

```bash
uv run python .claude/scripts/youtube/renew_playlists.py \
  --commit --max-videos 1 [--playlist PLAYLIST_ID]
```

An explicit `--playlist` also runs a playlist whose sync is disabled.

## Credentials

- `YOUTUBE_API_KEY`: a server key for the YouTube Data API and Places API,
  read from `application-local.conf` when unset. The Maps key in
  `google-maps-api-key` is referrer-restricted and cannot be used.
- Admin API: a short-lived admin JWT minted from `AUTH_JWT_SECRET`, or locally
  from `deploy/secrets/secrets.enc.yaml` with SOPS. The token is re-minted
  before it expires during a long run.
- Codex and Claude run in an empty temporary directory without tools and
  without SOPS, Google, GitHub, YouTube, Anthropic API, or Admin API
  credentials. The admin token is never passed to an agent.
- `ANTHROPIC_API_KEY` is removed from the Claude environment, so the fallback
  uses the Claude subscription and never bills per token.

## Scheduling

Schedule the committed command with launchd or cron on a machine YouTube does
not block; it does not need a Claude Code session. YouTube blocks captions and media downloads
from datacenter IPs, so the cluster cannot run it.

`PROCESSING` marks a video in progress, but run only one schedule at a time to
avoid processing the same video twice.

## Approval Boundary

Extracted candidates start as `PENDING`. An admin approves or rejects each one
with `PATCH /admin/youtube/extracted-places/{id}`; approval adds a spot to the
playlist's Sunrei, using the reviewer's place or the geocoded suggestion. The
video becomes `COMPLETED` once no candidate is pending. Rejected candidates
remain for reference.

A candidate whose name the extractor marked unknown ("상호 미상") gets no
suggestion, because a search by what the video shows and its area returns
whatever place is nearby.
A ready identity requires exact source-backed name, area and premises fields.
The matcher keeps the raw provider response and identity revision. A differing
provider name or unresolved branch/address is held without an attached place.
These text-only agents cannot browse or resolve historical moves; research
held cases on the web before approving. Places lookups request up to 5
candidates with `types` and `businessStatus` so transit stops and bare building
premises do not shadow the target venue, and `geocode.py` supports `--map-url`
to cross-check creator Google Maps short-link CIDs. Stage 05 independent/final
review remains manual/admin-owned; automated stages 01–04 never approve a spot.
See "Reviewing Candidates" in
`.agents/skills/youtube-to-sunrei/references/playlist-renewal.md`.

To replay a candidate before approval, run
`python3 .claude/scripts/youtube/preview_review.py <workspace>` and open the
printed loopback URL. Choose a place to load its video at the reviewed scene.
The page shows the stored candidate time when it differs, lists all target
playlists when a video belongs to multiple playlists, and provides a YouTube
link for videos that restrict embedding. Closing the process stops the preview.

For a completed local renewal review with `review-data.json`, run
`python3 .claude/scripts/youtube/export_reviewed_locations.py <workspace>` to
regenerate its `locations.json`. Each verified row carries its reviewed public
name, the Google label in `provenance.googlePlaceName`, and the same Google place
ID; each video keeps its full `playlists` list so videos belonging to multiple
playlists keep every target Sunrei, and non-verified rows stay under
`heldLocations`. Pass the reviewed name as `place.name` when approving a new
Place. An existing shared Place keeps its canonical name.

Comments default to at most 20 thread pages and 20 pages per reply thread;
partial/failed coverage is explicit and retried rather than cached complete.
The API does not expose pin status. Metadata-only candidates may be collected
when timed evidence is unavailable, with scene time unknown. If all timed
sources fail and metadata yields no candidates, the video stays failed for
retry rather than being declared complete. Members-only skips take priority.
Actual timed evidence at 0 produces `timestampSeconds: 0`. Metadata/comment
quotes keep `startSeconds: null` in both local artifacts and the admin evidence
DTO (`timestampSeconds` also remains null).

Run the offline matching-guard regression suite with:

```bash
python3 .claude/scripts/youtube/eval_matching.py
```

## Playlist covers

Playlist metadata includes the playlist resource's own `thumbnailUrl`.
Workspace creation, registration and committed renewal send one large cover to
`POST /admin/images/upload-url`. The server downloads it, generates size
variants, and stores them in S3; the returned URLs and actual dimensions are
saved as one group in `Sunrei.images`. Small list rows can use the 200px variant
while larger versions remain available for detail views.

Empty covers and a single cover group whose URLs match the current YouTube
playlist cover are migrated. Already stored S3 covers and other custom covers
are kept. A playlist link must match before its cover is used. Upload failure
keeps the old cover; a cover edited during upload is reported as `kept_changed`.
This never changes spots or publication. Individual video covers and channel
avatars keep their current behavior.

To fill covers on existing registered playlists without collecting videos or
extracting places, preview eligibility and then copy the images:

```bash
uv run python .claude/scripts/youtube/playlist_covers.py [--playlist PLAYLIST_ID]
uv run python .claude/scripts/youtube/playlist_covers.py [--playlist PLAYLIST_ID] --commit
```

The command uses `SUNREI_API_URL` (production by default). It leaves an existing
custom Sunrei cover, an unlinked playlist, or a mismatched Sunrei link unchanged.
Dry-run makes no image upload or content write. After an uncertain upload or
write, inspect the live Sunrei before retrying.
