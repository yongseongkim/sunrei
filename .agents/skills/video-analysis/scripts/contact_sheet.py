"""Build timestamped contact sheets from explicit times, intervals, or ffmpeg scene cuts."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import inspect_frames


# libfreetype(drawtext)이나 Pillow 없이 헤더 시각을 그리려고 5x7 비트맵 글꼴을 내장한다.
FONT_5X7 = {
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00100", "00100"),
    "#": ("01010", "11111", "01010", "01010", "01010", "11111", "01010"),
    "-": ("00000", "00000", "00000", "11111", "00000", "00000", "00000"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    "s": ("00000", "00000", "01111", "10000", "01110", "00001", "11110"),
}

CLOCK_RE = re.compile(r"^(\d+):(\d{2})(?::(\d{2}))?(?:\.(\d+))?$")
PTS_TIME_RE = re.compile(r"\bpts_time:\s*(-?\d+(?:\.\d+)?)")


def parse_time_token(value):
    text = str(value).strip()
    if not text:
        raise ValueError("Empty timestamp value")
    if ":" in text:
        match = CLOCK_RE.fullmatch(text)
        if not match:
            raise ValueError(f"Invalid timestamp: {value}")
        first, second, third, frac = match.groups()
        fraction = float("0." + frac) if frac else 0.0
        if third is not None:
            hours, minutes, seconds = int(first), int(second), int(third)
            if minutes >= 60 or seconds >= 60:
                raise ValueError(f"Invalid H:MM:SS timestamp: {value}")
            return hours * 3600 + minutes * 60 + seconds + fraction
        minutes, seconds = int(first), int(second)
        if seconds >= 60:
            raise ValueError(f"Invalid MM:SS timestamp: {value}")
        return minutes * 60 + seconds + fraction
    try:
        seconds = float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid seconds value: {value}") from exc
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"Use finite, nonnegative seconds: {value}")
    return seconds


def parse_times_text(text):
    stripped = text.strip()
    if not stripped:
        return []
    if stripped[0] in "[{":
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if payload is not None:
            if isinstance(payload, dict):
                raw = payload.get("cuts") if "cuts" in payload else payload.get("times")
                if not isinstance(raw, list):
                    raise ValueError("JSON times file must be a list or contain a 'cuts'/'times' list")
            elif isinstance(payload, list):
                raw = payload
            else:
                raise ValueError("JSON times file must be a list or object")
            return [parse_time_token(item) for item in raw]

    showinfo_hits = PTS_TIME_RE.findall(stripped)
    if showinfo_hits:
        values = [float(item) for item in showinfo_hits]
        return [value for value in values if math.isfinite(value) and value >= 0]

    times = []
    for line in stripped.splitlines():
        body = line.split("#", 1)[0].strip()
        if not body:
            continue
        for token in re.split(r"[\s,]+", body):
            if token:
                times.append(parse_time_token(token))
    return times


def format_timestamp(seconds, fractional=False):
    if seconds < 0:
        seconds = 0.0
    # 내림 초를 사용해 영상 끝 부근 프레임 라벨이 전체 길이를 넘기지 않도록 맞춘다.
    whole = int(math.floor(seconds + 1e-9))
    tenth = int(math.floor((seconds - whole + 1e-9) * 10)) if fractional else 0
    if tenth >= 10:
        whole += 1
        tenth = 0
    hours, remainder = divmod(whole, 3600)
    minutes, secs = divmod(remainder, 60)
    base = f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"
    return f"{base}.{tenth}" if fractional and tenth else base


def probe_video_info(media):
    if not shutil.which("ffprobe"):
        raise ValueError("ffprobe is required to inspect video dimensions and duration")
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "format=format_name,duration,start_time:stream=width,height,sample_aspect_ratio,duration",
            "-of", "json", str(media),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise ValueError("ffprobe: " + result.stderr.strip()[-500:])
    payload = json.loads(result.stdout)
    streams = payload.get("streams") or []
    if not streams:
        raise ValueError(f"No video stream found in {media}")
    stream = streams[0]
    width = int(stream["width"])
    height = int(stream["height"])
    sar = str(stream.get("sample_aspect_ratio") or "1:1")
    sar_num, sar_den = (int(part) for part in sar.split(":")) if ":" in sar else (1, 1)
    if sar_num > 0 and sar_den > 0:
        display_width = width * sar_num / sar_den
    else:
        display_width = float(width)

    duration = None
    if stream.get("duration") is not None:
        duration = float(stream["duration"])
    else:
        fmt = payload.get("format") or {}
        if fmt.get("duration") is not None:
            duration = float(fmt["duration"])
            formats = set(str(fmt.get("format_name") or "").split(","))
            start_time = fmt.get("start_time")
            # Matroska/WebM의 format.duration은 start_time 오프셋을 포함한 마지막 PTS다.
            if formats.intersection({"matroska", "webm"}) and start_time is not None:
                offset = float(start_time)
                if math.isfinite(offset) and 0 < offset < duration:
                    duration -= offset
    if duration is not None and (not math.isfinite(duration) or duration < 0):
        duration = None
    return {
        "width": width,
        "height": height,
        "displayWidth": display_width,
        "duration": duration,
    }


def detect_scene_cuts(media, threshold=0.35, min_gap=1.0):
    if not math.isfinite(threshold) or not (0.0 < threshold < 1.0):
        raise ValueError("scene_threshold must be between 0 and 1 (exclusive)")
    if not math.isfinite(min_gap) or min_gap < 0:
        raise ValueError("min_gap must be finite and nonnegative")
    command = [
        "ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-xerror", "-copyts", "-start_at_zero",
        "-i", str(media), "-map", "0:v:0", "-an",
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-",
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise ValueError("ffmpeg: " + result.stderr[-1500:])
    log = "\n".join(line for line in result.stderr.splitlines() if "Parsed_showinfo_" in line)
    base = re.search(r"config in time_base:\s*(\d+)/(\d+)", log)
    pts_values = re.findall(r"\bn:\s*\d+\s+pts:\s*(-?\d+)", log)
    if pts_values and not base:
        raise ValueError("Missing time_base in ffmpeg showinfo output")
    raw_cuts = [int(p) * int(base[1]) / int(base[2]) for p in pts_values] if base else []
    cuts = []
    last_kept = 0.0
    for cut in sorted(raw_cuts):
        if cut <= 0:
            continue
        if cut - last_kept < min_gap - 1e-9:
            continue
        cuts.append(round(cut, 3))
        last_kept = cut
    return cuts


def plan_scene_samples(cuts, duration, offset=2.5):
    if not math.isfinite(offset) or offset < 0:
        raise ValueError("offset must be finite and nonnegative")
    boundaries = [0.0] + [
        float(cut) for cut in sorted(set(cuts))
        if cut > 0 and (duration is None or cut < duration)
    ]
    samples = []
    for index, clip_start in enumerate(boundaries):
        clip_end = boundaries[index + 1] if index + 1 < len(boundaries) else duration
        if clip_end is not None and clip_start + offset >= clip_end:
            sample = clip_start + (clip_end - clip_start) * 0.5
        else:
            sample = clip_start + offset
        samples.append(round(sample, 3))
    return samples


def plan_interval_samples(duration, interval, start=0.0, end=None):
    if duration is None or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Video duration is required for --interval sampling")
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("interval must be a positive finite number of seconds")
    if not math.isfinite(start) or start < 0:
        raise ValueError("start must be finite and nonnegative")
    limit = duration if end is None else min(float(end), duration)
    if not math.isfinite(limit) or limit < start:
        raise ValueError("end must be greater than or equal to start")
    samples = []
    step = 0
    while True:
        current = round(start + step * interval, 3)
        if current >= limit - 1e-9 and step > 0:
            break
        if current > limit + 1e-9:
            break
        samples.append(current)
        step += 1
    return samples


def _subsample_evenly(items, max_count):
    if max_count is None or len(items) <= max_count:
        return list(items)
    if max_count == 1:
        return [items[0]]
    stride = (len(items) - 1) / (max_count - 1)
    return [items[round(i * stride)] for i in range(max_count)]


def _even_int(value, minimum=2):
    rounded = max(minimum, int(round(value)))
    return rounded if rounded % 2 == 0 else rounded + 1


def _compute_tile_height(video_info, tile_width, tile_height):
    if tile_height is not None:
        if tile_height < 36:
            raise ValueError("tile_height must be at least 36 pixels")
        return _even_int(tile_height, minimum=36)
    ratio = video_info["height"] / max(1.0, video_info["displayWidth"])
    # 세로 영상(9:16)에서 시트가 과도하게 길어지지 않도록 기본 높이를 타일 너비의 0.35~1배로 제한한다.
    clamped_ratio = min(1.0, max(0.35, ratio))
    return _even_int(tile_width * clamped_ratio, minimum=36)


def _escape_concat_path(path):
    return str(path).replace("'", "'\\''")


def _decode_tiles_rgb24(image_paths, tile_width, tile_height, work_dir):
    vf = (
        f"scale={tile_width}:{tile_height}:force_original_aspect_ratio=decrease,"
        f"pad={tile_width}:{tile_height}:(ow-iw)/2:(oh-ih)/2:color=0x111111"
    )
    frame_bytes = tile_width * tile_height * 3
    if len(image_paths) == 1:
        res = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-v", "error", "-nostdin",
                "-i", str(image_paths[0]), "-vf", vf,
                "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ],
            capture_output=True,
        )
        if res.returncode != 0 or len(res.stdout) != frame_bytes:
            raise ValueError("ffmpeg failed to decode tile frame: " + res.stderr.decode(errors="replace")[-500:])
        return {image_paths[0]: res.stdout}

    manifest = work_dir / "concat.txt"
    manifest.write_text(
        "\n".join(f"file '{_escape_concat_path(path)}'" for path in image_paths) + "\n",
        encoding="utf-8",
    )
    res = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-v", "error", "-nostdin",
            "-f", "concat", "-safe", "0", "-i", str(manifest),
            "-vf", vf, "-fps_mode", "passthrough",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        capture_output=True,
    )
    if res.returncode == 0 and len(res.stdout) == len(image_paths) * frame_bytes:
        return {
            path: res.stdout[idx * frame_bytes : (idx + 1) * frame_bytes]
            for idx, path in enumerate(image_paths)
        }
    decoded = {}
    for path in image_paths:
        decoded.update(_decode_tiles_rgb24([path], tile_width, tile_height, work_dir))
    return decoded


def _fill_rect(canvas, canvas_w, x0, y0, width, height, color_rgb):
    row_bytes = bytes(color_rgb) * width
    stride = canvas_w * 3
    for dy in range(height):
        start = (y0 + dy) * stride + x0 * 3
        canvas[start : start + width * 3] = row_bytes


def _draw_text(canvas, canvas_w, canvas_h, x0, y0, text, scale, color_rgb):
    pixel = bytes(color_rgb) * scale
    stride = canvas_w * 3
    cursor_x = x0
    for ch in text:
        glyph = FONT_5X7.get(ch, FONT_5X7[" "])
        if cursor_x + 5 * scale > canvas_w:
            break
        for row_idx, row in enumerate(glyph):
            py_base = y0 + row_idx * scale
            if py_base + scale > canvas_h:
                break
            for col_idx, bit in enumerate(row):
                if bit != "1":
                    continue
                px = cursor_x + col_idx * scale
                for sy in range(scale):
                    pos = (py_base + sy) * stride + px * 3
                    canvas[pos : pos + 3 * scale] = pixel
        cursor_x += 6 * scale


def _blit_tile(canvas, canvas_w, tile_rgb, tile_w, tile_h, dst_x, dst_y):
    row_len = tile_w * 3
    canvas_stride = canvas_w * 3
    for dy in range(tile_h):
        src = dy * row_len
        dst = (dst_y + dy) * canvas_stride + dst_x * 3
        canvas[dst : dst + row_len] = tile_rgb[src : src + row_len]


def _render_sheet_jpeg(cells, decoded_rgb, cols, rows, tile_w, tile_h, out_path):
    gutter = 6
    scale = 2 if tile_w >= 200 else 1
    header_h = 24 if scale == 2 else 14
    cell_h = header_h + tile_h
    actual_rows = min(rows, math.ceil(len(cells) / cols))
    actual_cols = min(cols, len(cells)) if actual_rows == 1 else cols

    sheet_w = _even_int(gutter + actual_cols * (tile_w + gutter))
    sheet_h = _even_int(gutter + actual_rows * (cell_h + gutter))
    bg_rgb = (12, 12, 14)
    header_rgb = (28, 28, 34)
    text_rgb = (244, 244, 248)

    canvas = bytearray(bytes(bg_rgb) * (sheet_w * sheet_h))
    text_y_pad = (header_h - 7 * scale) // 2

    for slot, cell in enumerate(cells):
        row_idx, col_idx = divmod(slot, actual_cols)
        cell_x = gutter + col_idx * (tile_w + gutter)
        cell_y = gutter + row_idx * (cell_h + gutter)
        _fill_rect(canvas, sheet_w, cell_x, cell_y, tile_w, header_h, header_rgb)
        label = f"#{cell['index']:02d} {cell['timestamp']}"
        _draw_text(canvas, sheet_w, sheet_h, cell_x + 6, cell_y + text_y_pad, label, scale, text_rgb)
        _blit_tile(canvas, sheet_w, decoded_rgb[cell["_imagePath"]], tile_w, tile_h, cell_x, cell_y + header_h)

    res = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-v", "error", "-nostdin", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{sheet_w}x{sheet_h}",
            "-i", "-", "-q:v", "3", str(out_path),
        ],
        input=bytes(canvas),
        capture_output=True,
    )
    if res.returncode != 0:
        raise ValueError("ffmpeg failed to encode contact sheet: " + res.stderr.decode(errors="replace")[-500:])
    return sheet_w, sheet_h


def build_contact_sheets(
    media,
    output,
    *,
    times=None,
    scene_threshold=None,
    offset=2.5,
    min_gap=1.0,
    interval=None,
    start=0.0,
    end=None,
    times_file=None,
    cols=2,
    rows=5,
    tile_width=480,
    tile_height=None,
    max_frames=None,
):
    modes = [
        name for name, active in (
            ("at", times is not None),
            ("scene", scene_threshold is not None),
            ("interval", interval is not None),
            ("times-file", times_file is not None),
        )
        if active
    ]
    if len(modes) != 1:
        raise ValueError("Specify exactly one of --at, --scene-threshold, --interval, or --times-file")
    mode = modes[0]
    if cols < 1 or rows < 1:
        raise ValueError("cols and rows must be at least 1")
    if tile_width < 64:
        raise ValueError("tile_width must be at least 64 pixels")
    if max_frames is not None and max_frames < 1:
        raise ValueError("max_frames must be at least 1")

    media = Path(media).resolve(strict=True)
    output = Path(output)
    video_info = probe_video_info(media)
    tile_w = _even_int(tile_width, minimum=64)
    tile_h = _compute_tile_height(video_info, tile_w, tile_height)

    cuts = None
    if mode == "at":
        requested = [parse_time_token(t) for t in times]
    elif mode == "times-file":
        requested = parse_times_text(Path(times_file).read_text(encoding="utf-8"))
    elif mode == "interval":
        requested = plan_interval_samples(video_info["duration"], interval, start=start, end=end)
    else:
        cuts = detect_scene_cuts(media, threshold=scene_threshold, min_gap=min_gap)
        requested = plan_scene_samples(cuts, video_info["duration"], offset=offset)

    if not requested:
        raise ValueError("No sample timestamps resolved for contact sheet")
    requested = _subsample_evenly(sorted(set(requested)), max_frames)

    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staging = Path(temp) / "sheets"
        staging.mkdir()
        extract_dir = Path(temp) / "extracted"
        frames_manifest = inspect_frames.extract(media, requested, f"Contact sheet ({mode})", extract_dir)
        frames_report = json.loads(frames_manifest.read_text(encoding="utf-8"))
        frames_dir = frames_manifest.parent

        extracted_entries = []
        skipped = []
        for entry in frames_report["frames"]:
            if entry["status"] == "extracted":
                extracted_entries.append({
                    "requestedSeconds": entry["requestedSeconds"],
                    "timeSeconds": entry["timeSeconds"],
                    "_imagePath": frames_dir / entry["image"],
                })
            else:
                skipped.append(entry)

        # 마지막 컷의 오프셋이 컨테이너 duration 오차로 영상 끝을 넘어가면 컷 시작 시각으로 한 번 재시도한다.
        if mode == "scene" and skipped and cuts:
            fallback_time = cuts[-1]
            if all(abs(e["timeSeconds"] - fallback_time) > 1e-6 for e in extracted_entries):
                try:
                    fb_manifest = inspect_frames.extract(media, [fallback_time], "Contact sheet fallback", extract_dir)
                    fb_frame = json.loads(fb_manifest.read_text(encoding="utf-8"))["frames"][0]
                    if fb_frame["status"] == "extracted":
                        extracted_entries.append({
                            "requestedSeconds": fallback_time,
                            "timeSeconds": fb_frame["timeSeconds"],
                            "_imagePath": fb_manifest.parent / fb_frame["image"],
                        })
                        skipped = [item for item in skipped if item["requestedSeconds"] < fallback_time]
                except ValueError:
                    pass

        if not extracted_entries:
            raise ValueError("No frames could be extracted for contact sheet")

        use_fractional = any(
            int(round(a["timeSeconds"])) == int(round(b["timeSeconds"]))
            and abs(a["timeSeconds"] - b["timeSeconds"]) > 1e-3
            for a, b in zip(extracted_entries, extracted_entries[1:])
        )
        unique_paths = list(dict.fromkeys(entry["_imagePath"] for entry in extracted_entries))
        decoded = _decode_tiles_rgb24(unique_paths, tile_w, tile_h, Path(temp))

        per_sheet = cols * rows
        sheets = []
        for sheet_index in range(0, len(extracted_entries), per_sheet):
            chunk = extracted_entries[sheet_index : sheet_index + per_sheet]
            sheet_num = sheet_index // per_sheet + 1
            image_name = f"sheet-{sheet_num:03d}.jpg"
            cells = []
            for local_idx, entry in enumerate(chunk):
                row_idx, col_idx = divmod(local_idx, cols)
                cells.append({
                    "index": sheet_index + local_idx + 1,
                    "row": row_idx,
                    "col": col_idx,
                    "requestedSeconds": entry["requestedSeconds"],
                    "timeSeconds": entry["timeSeconds"],
                    "timestamp": format_timestamp(entry["timeSeconds"], fractional=use_fractional),
                    "_imagePath": entry["_imagePath"],
                })
            sheet_w, sheet_h = _render_sheet_jpeg(
                cells, decoded, cols, rows, tile_w, tile_h, staging / image_name
            )
            sheets.append({
                "image": image_name,
                "width": sheet_w,
                "height": sheet_h,
                "cells": [{k: v for k, v in cell.items() if not k.startswith("_")} for cell in cells],
            })

        report = {
            "media": str(media),
            "mode": mode,
            "grid": {"cols": cols, "rows": rows, "tileWidth": tile_w, "tileHeight": tile_h},
            "durationSeconds": video_info["duration"],
            "sheets": sheets,
            "skipped": skipped,
        }
        if cuts is not None:
            report["sceneThreshold"] = scene_threshold
            report["offsetSeconds"] = offset
            report["cuts"] = cuts
        (staging / "sheets.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        dest = output / ("sheets-" + Path(temp).name)
        staging.rename(dest)
    return dest / "sheets.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path, help="Original media file")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--at", nargs="+", help="Explicit playback times (seconds or MM:SS / H:MM:SS)")
    source.add_argument("--scene-threshold", type=float, help="Detect scene cuts with select='gt(scene,THRESH)' (e.g. 0.35)")
    source.add_argument("--interval", type=float, help="Fixed sampling interval in seconds")
    source.add_argument("--times-file", type=Path, help="File with timestamps, JSON list, or ffmpeg showinfo log")
    parser.add_argument("--offset", type=float, default=2.5, help="Seconds after each scene cut to sample (default: 2.5)")
    parser.add_argument("--min-gap", type=float, default=1.0, help="Minimum seconds between detected scene cuts (default: 1.0)")
    parser.add_argument("--start", type=float, default=0.0, help="Start time for --interval sampling (default: 0)")
    parser.add_argument("--end", type=float, help="Optional end time for --interval sampling")
    parser.add_argument("--cols", type=int, default=2, help="Grid columns per sheet (default: 2)")
    parser.add_argument("--rows", type=int, default=5, help="Grid rows per sheet (default: 5)")
    parser.add_argument("--tile-width", type=int, default=480, help="Tile width in pixels (default: 480)")
    parser.add_argument("--tile-height", type=int, help="Optional tile height in pixels")
    parser.add_argument("--max-frames", type=int, help="Optional cap on total sampled frames (evenly subsampled)")
    parser.add_argument("--out", required=True, type=Path, help="Output directory for generated contact sheets")
    args = parser.parse_args()

    try:
        manifest = build_contact_sheets(
            args.media,
            args.out,
            times=args.at,
            scene_threshold=args.scene_threshold,
            offset=args.offset,
            min_gap=args.min_gap,
            interval=args.interval,
            start=args.start,
            end=args.end,
            times_file=args.times_file,
            cols=args.cols,
            rows=args.rows,
            tile_width=args.tile_width,
            tile_height=args.tile_height,
            max_frames=args.max_frames,
        )
        print(manifest)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
