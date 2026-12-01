"""Transcribe one complete media file with MLX Whisper on Apple Silicon."""

import argparse
from importlib.metadata import version
import math
from pathlib import Path

try:
    import mlx_whisper
except ImportError:  # pragma: no cover - pure helpers remain importable without mlx-whisper
    mlx_whisper = None

from video_evidence import write_json


def sanitize_json_numbers(value):
    """Replace non-finite floats (NaN/Inf) with None so strict JSON serialization succeeds."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: sanitize_json_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize_json_numbers(item) for item in value]
    return value


def prepare_transcript(result, model, engine_version=None):
    if not isinstance(result, dict) or not isinstance(result.get("segments"), list):
        raise ValueError("Expected a list of speech segments")
    prepared = dict(result)
    prepared.update(
        model=model,
        engine="mlx-whisper",
        engine_version=engine_version if engine_version is not None else version("mlx-whisper"),
    )
    return sanitize_json_numbers(prepared)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--language", default="auto", help="Spoken language code or auto")
    parser.add_argument("--model", default="mlx-community/whisper-large-v3-mlx")
    args = parser.parse_args()
    engine = mlx_whisper
    if engine is None:
        import mlx_whisper as engine

    result = engine.transcribe(
        str(args.media), path_or_hf_repo=args.model, language=None if args.language == "auto" else args.language,
        task="transcribe", word_timestamps=True, condition_on_previous_text=False,
        verbose=None,
    )
    prepared = prepare_transcript(result, args.model)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, prepared)
    print(f"{args.media.name}: {len(prepared['segments'])} segments", flush=True)


if __name__ == "__main__":
    main()
