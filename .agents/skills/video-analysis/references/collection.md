# Collect video evidence

Use the caller's media and retention settings.
`RUN` is the directory for one video, `SKILL` is the skill directory, and `VIDEO` is the original media path.
Start with the inputs already available.

For an ad-hoc run with no output directory, create a private temporary directory with `RUN=$(mktemp -d "${TMPDIR:-/tmp}/video-analysis.XXXXXXXX")`.
Tell the caller where retained results are.
Choose a persistent directory when they ask to reuse them later.

## Media, captions, and metadata

Download media and metadata separately from captions.
YouTube can rate-limit subtitle endpoints (HTTP 429) independently of the video stream, so keeping captions in a second command prevents a subtitle failure from aborting the video download.
Replace `ko` with the source language and record whether each track is uploader-provided or auto-generated.

```sh
yt-dlp --no-playlist --write-info-json \
  -o "$RUN/source/%(id)s.%(ext)s" --print after_move:filepath -- "$URL"
```

When captions cover speech and media is needed only for visual checks, prefer a video-only 720p stream:

```sh
yt-dlp --no-playlist -f "bestvideo[height<=720]/best[height<=720]" \
  --write-info-json -o "$RUN/source/%(id)s.%(ext)s" --print after_move:filepath -- "$URL"
```

Download manual and auto-generated captions to separate subdirectories so both tracks stay intact for silent-gap comparison.
Run subtitle and comment requests sequentially rather than in parallel bursts to avoid YouTube bot checks or HTTP 429.

```sh
yt-dlp --no-playlist --skip-download --write-subs \
  --sub-langs ko --sub-format vtt --convert-subs vtt \
  -o "$RUN/source/manual/%(id)s.%(ext)s" -- "$URL"
yt-dlp --no-playlist --skip-download --write-auto-subs \
  --sub-langs ko --sub-format vtt --convert-subs vtt \
  -o "$RUN/source/auto/%(id)s.%(ext)s" -- "$URL"
```

Use the printed path for `VIDEO`.
Copy or link the original `.info.json` to `$RUN/metadata.json` and, when a subtitle command succeeds, copy or link the primary track to `$RUN/captions.vtt` while keeping the auto track available for gap comparison.
If captions fail or return HTTP 429, record the failure and continue with local Whisper speech transcription and Vision OCR (Optical Character Recognition).
Read the description and chapters from metadata.
For local files, assign a stable video ID.
Record access failures.
Use external transcription only when selected by the caller.

Check the description and pinned or uploader comments for updated prompts, external links, deadlines, sponsorship or affiliate disclosures, and creator replies.
Look for comments in existing metadata first.
Fetch pinned and top comments first so busy channels finish quickly without downloading thousands of unrelated replies, and drop `max_comments` only when searching deeper viewer threads:

```sh
yt-dlp --no-playlist --skip-download --write-info-json --write-comments \
  --extractor-args "youtube:comment_sort=top;max_comments=30,all,10" \
  -o "$RUN/comments/%(id)s.%(ext)s" -- "$URL"
```

Match replies to their parent comment and verify the author's channel against the uploader before attributing a comment or reply to the creator.

## Speech and on-screen text

On Apple Silicon, use local MLX Whisper for word timestamps.
Set the language to match the speech.

```sh
uv run --with mlx-whisper python "$SKILL/scripts/transcribe.py" "$VIDEO" "$RUN/asr.json" --language ko
```

Other Whisper implementations can supply `asr.json` with `start`, `end`, and `text` on each segment.
Check for audio with `ffprobe -v error -select_streams a -show_entries stream=index "$VIDEO"`.
Record missing audio or unavailable tools.
Attribute captions from silent media to the caption track.

For macOS Vision OCR, sample the original from time zero into a fresh empty frame directory.
The example uses one frame per second.
For a long recording, use a coarser rate for an overview and inspect short changes around candidate times.
Match the sampling rate in both commands so file numbers map to playback time.
Choose recognition languages for the on-screen writing: for example, use `ko-KR,ja-JP,en-US` when Korean captions or overlays appear alongside Japanese storefronts or menus, and add `zh-Hans`/`zh-Hant` when Chinese signs appear.

```sh
mkdir -p "$RUN/ocr-frames"
ffmpeg -nostdin -n -i "$VIDEO" -vf fps=1:start_time=0:round=up -q:v 3 "$RUN/ocr-frames/%07d.jpg"
swift "$SKILL/scripts/ocr.swift" "$RUN/ocr-frames" 1 "$RUN/ocr.jsonl" ko-KR,en-US
```

Static overlays such as channel watermarks or multi-second captions repeat in consecutive frames.
Keep raw `ocr.jsonl` and `evidence_timeline.json` lossless for citations, and use `video_evidence.compact_ocr_events(events)` when feeding long OCR windows into a summary or extraction prompt.

The numbered-frame OCR command above assumes evenly spaced frames from the start of the video.
For clips or irregular samples, use each extracted frame's `timeSeconds` from `frames.json` as the OCR record's `time` on the original timeline.
If Vision fails, record the failure and inspect the relevant frames directly.
A successful scan may also return no text.

Other OCR tools can supply JSONL such as `{"time":12.0,"lines":[{"text":"OPEN","confidence":0.92}]}`.
Each Vision line also has `x`, `y`, `width`, and `height`, normalized to 0–1 from the top left of the original frame.
Timeline OCR events expose these as `boundingBox`.
Segment JSON accepts the same box at `segments[].boundingBox`.
Text and timing remain usable with missing or invalid coordinates.
Check regions separately when signs and captions use different languages.
Attribute on-screen writing to OCR.

## Existing inputs

The timeline builder reads the first file that exists in each row and preserves the originals.
If that file cannot be parsed, the track reports an error in `sources`.
Check the filename there before correcting an input.

| Track | Input files in order |
|---|---|
| Captions or reviewed primary transcript | `transcripts.reviewed.json`, `transcripts.json`, `captions.json`, `captions.vtt` |
| Speech | `audio_transcript.json`, `asr.json` |
| OCR | `onscreen_text.json`, `ocr.jsonl` |

Segment JSON uses `segments[]` with `start`, `end` or `duration`, and `text`.
A sampled OCR frame needs only a start time.
For `videos[]`, select the matching video ID.
Preserve collection errors such as `{"videoId":"…","error":"…"}`.
Combine evidence only on the same source timeline and count duplicated tracks once.

To inspect part of a long timeline, filter by playback time and keep each event's original zero-based index for citations.
This example includes captions already in progress at 120 seconds.

```sh
jq -c '.events | to_entries[] | select(.value.endSeconds >= 120 and .value.startSeconds < 150)
  | {eventIndex: .key} + .value' "$RUN/evidence_timeline.json"
```
