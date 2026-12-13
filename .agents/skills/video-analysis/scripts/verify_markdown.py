"""Audit video summary Markdown for timestamp link math, duration bounds, and list continuity."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit


FENCE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^[ \t]{0,3}#{1,6}(?:[ \t]+|$)")
HR_RE = re.compile(r"^[ \t]{0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
ORDERED_ITEM_RE = re.compile(r"^([ \t]*)(\d+)([.)])[ \t]+")
BULLET_ITEM_RE = re.compile(r"^([ \t]*)[-*+][ \t]+")
LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)\n]+)\)")
CLOCK_TOKEN_RE = re.compile(r"(?<![\d:])(\d+):(\d{2})(?::(\d{2}))?(?:\.(\d+))?(?![\d:])")
RANGE_RE = re.compile(
    r"(?<![\d:])(\d+:\d{2}(?::\d{2})?(?:\.\d+)?)"
    r"\s*(?:-|–|—|~)\s*"
    r"(\d+:\d{2}(?::\d{2})?(?:\.\d+)?)(?![\d:])"
)
STANDALONE_BRACKET_RE = re.compile(
    r"\[(\d+:\d{2}(?::\d{2})?(?:\.\d+)?(?:\s*(?:-|–|—|~)\s*\d+:\d{2}(?::\d{2})?(?:\.\d+)?)?)\](?!\s*[\(\[])"
)
HMS_PARAM_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s?)?$", re.IGNORECASE)
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}


def expand_indent(prefix):
    return len(prefix.replace("\t", "    "))


def mask_inline_code(line):
    """Replace inline code spans with spaces while preserving line indices."""
    out = list(line)
    index = 0
    length = len(line)
    while index < length:
        if line[index] != "`":
            index += 1
            continue
        tick_end = index
        while tick_end < length and line[tick_end] == "`":
            tick_end += 1
        delim = line[index:tick_end]
        close = line.find(delim, tick_end)
        if close == -1:
            index = tick_end
            continue
        for pos in range(index, close + len(delim)):
            out[pos] = " "
        index = close + len(delim)
    return "".join(out)


def parse_clock_timestamp(token):
    match = CLOCK_TOKEN_RE.fullmatch(token.strip())
    if not match:
        return None, f"Invalid timestamp token: {token}"
    first, second, third, frac = match.groups()
    fraction = float("0." + frac) if frac else 0.0
    if third is not None:
        hours, minutes, seconds = int(first), int(second), int(third)
        if minutes >= 60 or seconds >= 60:
            return None, f"Invalid H:MM:SS timestamp '{token}' (minutes and seconds must be < 60)"
        return hours * 3600 + minutes * 60 + seconds + fraction, None
    minutes, seconds = int(first), int(second)
    if seconds >= 60:
        return None, f"Invalid MM:SS timestamp '{token}' (seconds must be < 60)"
    return minutes * 60 + seconds + fraction, None


def parse_duration(value):
    text = str(value).strip()
    if not text:
        raise ValueError("Duration cannot be empty")
    if ":" in text:
        seconds, error = parse_clock_timestamp(text)
        if error:
            raise ValueError(error)
        return seconds
    try:
        seconds = float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid duration: {value}") from exc
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"Duration must be finite and nonnegative: {value}")
    return seconds


def probe_media_duration(media_path):
    media = Path(media_path).resolve(strict=True)
    if not shutil.which("ffprobe"):
        raise ValueError("ffprobe is required to inspect media duration")
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "format=format_name,duration,start_time:stream=duration",
            "-of", "json", str(media),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise ValueError("ffprobe: " + result.stderr.strip()[-500:])
    info = json.loads(result.stdout)
    streams = info.get("streams") or []
    if streams and streams[0].get("duration") is not None:
        return parse_duration(streams[0]["duration"])
    fmt = info.get("format") or {}
    if fmt.get("duration") is None:
        raise ValueError(f"Could not determine duration from {media}")
    duration = parse_duration(fmt["duration"])
    formats = set(str(fmt.get("format_name") or "").split(","))
    start_time = fmt.get("start_time")
    # Matroska/WebM의 format.duration은 start_time이 0이 아닐 때 마지막 PTS를 보고하므로 시작 오프셋을 뺀다.
    if formats.intersection({"matroska", "webm"}) and start_time is not None:
        offset = float(start_time)
        if math.isfinite(offset) and 0 < offset < duration:
            duration -= offset
    return duration


def load_duration(duration=None, metadata_path=None, media_path=None):
    provided = sum(item is not None for item in (duration, metadata_path, media_path))
    if provided > 1:
        raise ValueError("Specify at most one of --duration, --metadata, or --media")
    if duration is not None:
        return parse_duration(duration)
    if metadata_path is not None:
        data = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
        for key in ("duration", "durationSeconds"):
            if data.get(key) is not None:
                return parse_duration(data[key])
        raise ValueError(f"No duration or durationSeconds field in {metadata_path}")
    if media_path is not None:
        return probe_media_duration(media_path)
    return None


def parse_url_time_param(url):
    """Return (has_param, seconds, error_code, error_message) for t= or start=."""
    target = url.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    target = target.split()[0]
    parts = urlsplit(target)
    raw = None
    for source in (parts.query, parts.fragment):
        if not source:
            continue
        params = parse_qs(source, keep_blank_values=True)
        for key in ("t", "start"):
            if key in params and params[key]:
                raw = params[key][-1].strip()
                break
        if raw is not None:
            break
    if raw is None:
        return False, None, None, None
    if not raw:
        return True, None, "invalid-time-param", f"Empty time parameter in URL: {target}"
    if raw.startswith("-"):
        return True, None, "negative-timestamp", f"Negative time parameter '{raw}' in URL: {target}"
    numeric = re.fullmatch(r"(\d+(?:\.\d+)?)s?", raw, re.IGNORECASE)
    if numeric:
        return True, float(numeric.group(1)), None, None
    hms = HMS_PARAM_RE.fullmatch(raw)
    if hms and any(group is not None for group in hms.groups()):
        hours = int(hms.group(1) or 0)
        minutes = int(hms.group(2) or 0)
        seconds = float(hms.group(3) or 0)
        return True, hours * 3600 + minutes * 60 + seconds, None, None
    return True, None, "invalid-time-param", f"Unrecognized time parameter '{raw}' in URL: {target}"


def is_video_url(url):
    target = url.strip().split()[0]
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    host = (urlsplit(target).hostname or "").lower()
    return host in YOUTUBE_HOSTS or host.endswith(".youtube.com")


def extract_label_timestamps(label):
    """Extract either a single (start_token, None) or a range (start_token, end_token) from a label."""
    range_match = RANGE_RE.search(label)
    if range_match:
        return range_match.group(1), range_match.group(2)
    single_match = CLOCK_TOKEN_RE.search(label)
    if single_match:
        return single_match.group(0), None
    return None, None


def is_pure_timestamp_label(label):
    stripped = label.strip()
    return bool(RANGE_RE.fullmatch(stripped) or CLOCK_TOKEN_RE.fullmatch(stripped))


def _check_timestamp_pair(line_no, start_token, end_token, duration, issues):
    start_sec, start_err = parse_clock_timestamp(start_token)
    if start_err:
        issues.append({"line": line_no, "code": "invalid-timestamp-format", "message": start_err})
    end_sec = None
    if end_token is not None:
        end_sec, end_err = parse_clock_timestamp(end_token)
        if end_err:
            issues.append({"line": line_no, "code": "invalid-timestamp-format", "message": end_err})
        elif start_sec is not None and end_sec < start_sec:
            issues.append({
                "line": line_no,
                "code": "reversed-timestamp-range",
                "message": f"Timestamp range '{start_token}-{end_token}' ends before it starts",
            })
    if duration is not None:
        if end_sec is not None and end_sec > duration:
            issues.append({
                "line": line_no,
                "code": "timestamp-exceeds-duration",
                "message": f"Range end '{end_token}' ({end_sec:g}s) exceeds duration ({duration:g}s)",
            })
        elif end_token is None and start_sec is not None and start_sec > duration:
            issues.append({
                "line": line_no,
                "code": "timestamp-exceeds-duration",
                "message": f"Timestamp '{start_token}' ({start_sec:g}s) exceeds duration ({duration:g}s)",
            })
    return start_sec, end_sec


def _seconds_match(label_seconds, url_seconds):
    if abs(label_seconds - url_seconds) <= 1e-9:
        return True
    # YouTube URL의 t= 값은 정수 초만 지원하므로 소수 초 라벨은 내림 정수 초와 일치할 때 허용한다.
    return url_seconds == math.floor(url_seconds) and math.floor(label_seconds) == int(url_seconds)


def verify_markdown(text, duration=None, expected_count=None):
    if duration is not None and (not math.isfinite(duration) or duration < 0):
        raise ValueError("duration must be finite and nonnegative")
    if expected_count is not None and expected_count < 1:
        raise ValueError("expected_count must be at least 1")

    issues = []
    timestamp_links = 0
    standalone_timestamps = 0
    top_sequences = []

    fence_char = None
    fence_len = 0
    list_stack = []

    def finalize_top(entry):
        top_sequences.append({
            "startLine": entry["startLine"],
            "start": entry["start"],
            "end": entry["last"],
            "count": entry["count"],
            "clean": entry["clean"],
        })

    def pop_list_entry():
        entry = list_stack.pop()
        if not list_stack:
            finalize_top(entry)

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        fence_match = FENCE_RE.match(raw_line)
        if fence_match:
            marker = fence_match.group(1)
            if fence_char is None:
                fence_char, fence_len = marker[0], len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and not raw_line[fence_match.end():].strip():
                fence_char, fence_len = None, 0
            continue
        if fence_char is not None:
            continue

        # 1. 인라인 코드 바깥의 타임스탬프 링크와 단독 대괄호 시각([MM:SS])을 검사한다.
        clean_line = mask_inline_code(raw_line)
        without_links = list(clean_line)
        for match in LINK_RE.finditer(clean_line):
            for pos in range(match.start(), match.end()):
                without_links[pos] = " "
            label, target = match.group(1), match.group(2)
            has_param, url_sec, param_err_code, param_err_msg = parse_url_time_param(target)
            start_token, end_token = extract_label_timestamps(label)

            if has_param:
                timestamp_links += 1
                if param_err_code:
                    issues.append({"line": line_no, "code": param_err_code, "message": param_err_msg})
                elif duration is not None and url_sec > duration:
                    issues.append({
                        "line": line_no,
                        "code": "timestamp-exceeds-duration",
                        "message": f"Link time t={url_sec:g}s exceeds duration ({duration:g}s)",
                    })
                if start_token is not None:
                    start_sec, _ = _check_timestamp_pair(
                        line_no,
                        start_token,
                        end_token,
                        duration if end_token is not None else None,
                        issues,
                    )
                    if start_sec is not None and url_sec is not None and not _seconds_match(start_sec, url_sec):
                        issues.append({
                            "line": line_no,
                            "code": "timestamp-mismatch",
                            "message": (
                                f"Timestamp label '{start_token}' ({start_sec:g}s) "
                                f"does not match URL t={url_sec:g}s"
                            ),
                        })
            elif start_token is not None and is_pure_timestamp_label(label) and is_video_url(target):
                timestamp_links += 1
                issues.append({
                    "line": line_no,
                    "code": "missing-time-param",
                    "message": f"Video link '[{label}]({target.strip()})' is missing a t= or start= parameter",
                })
                _check_timestamp_pair(line_no, start_token, end_token, duration, issues)

        remainder = "".join(without_links)
        for match in STANDALONE_BRACKET_RE.finditer(remainder):
            standalone_timestamps += 1
            start_token, end_token = extract_label_timestamps(match.group(1))
            if start_token is not None:
                _check_timestamp_pair(line_no, start_token, end_token, duration, issues)

        # 2. 들여쓰기 단계별로 번호 목록의 연속성을 추적한다.
        if not raw_line.strip():
            continue
        if HEADING_RE.match(raw_line) or HR_RE.match(raw_line):
            while len(list_stack) > 1:
                list_stack.pop()
            if list_stack:
                list_stack[0]["broken"] = True
            continue

        ordered = ORDERED_ITEM_RE.match(raw_line)
        if ordered:
            indent = expand_indent(ordered.group(1))
            num = int(ordered.group(2))
            while list_stack and list_stack[-1]["indent"] > indent:
                pop_list_entry()

            if list_stack and list_stack[-1]["indent"] == indent:
                entry = list_stack[-1]
                is_top = len(list_stack) == 1
                if not entry["broken"]:
                    expected = entry["last"] + 1
                    if num == expected:
                        entry["last"] = num
                        entry["count"] += 1
                    elif num > expected:
                        missing = f"{expected}" if num == expected + 1 else f"{expected}..{num - 1}"
                        issues.append({
                            "line": line_no,
                            "code": "list-index-gap",
                            "message": f"Numbered list skipped {missing} (expected {expected}, got {num})",
                        })
                        entry["last"] = num
                        entry["count"] += 1
                        entry["clean"] = False
                    elif num == entry["last"]:
                        issues.append({
                            "line": line_no,
                            "code": "list-index-duplicate",
                            "message": f"Duplicate list index {num} (expected {expected})",
                        })
                        entry["clean"] = False
                    else:
                        issues.append({
                            "line": line_no,
                            "code": "list-index-order",
                            "message": f"List index decreased from {entry['last']} to {num} without a section break",
                        })
                        entry["last"] = num
                        entry["clean"] = False
                else:
                    if num == 1:
                        if is_top:
                            finalize_top(entry)
                        list_stack[-1] = {
                            "indent": indent,
                            "startLine": line_no,
                            "start": 1,
                            "last": 1,
                            "count": 1,
                            "broken": False,
                            "clean": True,
                        }
                    elif num == entry["last"] + 1:
                        entry["last"] = num
                        entry["count"] += 1
                        entry["broken"] = False
                    elif num > entry["last"] + 1:
                        expected = entry["last"] + 1
                        missing = f"{expected}" if num == expected + 1 else f"{expected}..{num - 1}"
                        issues.append({
                            "line": line_no,
                            "code": "list-index-gap",
                            "message": f"Continued list skipped {missing} (previous ended at {entry['last']}, resumed at {num})",
                        })
                        entry["last"] = num
                        entry["count"] += 1
                        entry["broken"] = False
                        entry["clean"] = False
                    else:
                        issues.append({
                            "line": line_no,
                            "code": "list-unexpected-start",
                            "message": f"New list starts at {num} instead of 1 (previous list ended at {entry['last']})",
                        })
                        if is_top:
                            finalize_top(entry)
                        list_stack[-1] = {
                            "indent": indent,
                            "startLine": line_no,
                            "start": num,
                            "last": num,
                            "count": 1,
                            "broken": False,
                            "clean": False,
                        }
            else:
                clean = num == 1
                if not clean:
                    issues.append({
                        "line": line_no,
                        "code": "list-unexpected-start",
                        "message": f"Numbered list starts at {num} instead of 1",
                    })
                list_stack.append({
                    "indent": indent,
                    "startLine": line_no,
                    "start": num,
                    "last": num,
                    "count": 1,
                    "broken": False,
                    "clean": clean,
                })
            continue

        # 번호 목록이 아닌 비어 있지 않은 줄은 현재 목록보다 깊이 들여쓴 경우에만 상위 목록을 이어 간다.
        bullet = BULLET_ITEM_RE.match(raw_line)
        line_indent = expand_indent(bullet.group(1) if bullet else raw_line[: len(raw_line) - len(raw_line.lstrip(" \t"))])
        while len(list_stack) > 1 and list_stack[-1]["indent"] >= line_indent:
            list_stack.pop()
        if list_stack and line_indent <= list_stack[-1]["indent"]:
            list_stack[-1]["broken"] = True

    if list_stack:
        finalize_top(list_stack[0])

    if expected_count is not None:
        matched = any(
            seq["start"] == 1 and seq["end"] == expected_count and seq["count"] == expected_count and seq["clean"]
            for seq in top_sequences
        )
        if not matched:
            found = ", ".join(f"{seq['start']}..{seq['end']} ({seq['count']} items)" for seq in top_sequences) or "none"
            issues.append({
                "line": 0,
                "code": "expected-count-mismatch",
                "message": f"Expected a continuous 1..{expected_count} numbered list, found: {found}",
            })

    return {
        "ok": not issues,
        "duration": duration,
        "stats": {
            "timestampLinks": timestamp_links,
            "standaloneTimestamps": standalone_timestamps,
            "numberedSequences": [
                {k: seq[k] for k in ("startLine", "start", "end", "count")}
                for seq in top_sequences
            ],
        },
        "issues": issues,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("markdown", type=Path, help="Markdown file to audit")
    parser.add_argument("--duration", help="Video duration in seconds or MM:SS / H:MM:SS")
    parser.add_argument("--metadata", type=Path, help="metadata.json or evidence_timeline.json with duration")
    parser.add_argument("--media", type=Path, help="Original media file to probe duration with ffprobe")
    parser.add_argument("--expected-count", type=int, help="Expected item count for a continuous 1..N catalog list")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON report")
    args = parser.parse_args()

    try:
        text = args.markdown.read_text(encoding="utf-8")
        duration = load_duration(args.duration, args.metadata, args.media)
        report = verify_markdown(text, duration=duration, expected_count=args.expected_count)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif report["ok"]:
        seqs = ", ".join(f"{s['start']}..{s['end']}" for s in report["stats"]["numberedSequences"]) or "none"
        print(
            f"OK: {report['stats']['timestampLinks']} timestamp links, "
            f"{report['stats']['standaloneTimestamps']} standalone timestamps, "
            f"lists [{seqs}]"
        )
    else:
        for issue in report["issues"]:
            prefix = f"line {issue['line']}" if issue["line"] else "document"
            print(f"{prefix}: [{issue['code']}] {issue['message']}")
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
