"""Locate the vendored video-analysis skill used by Sunrei's collectors."""

import json
import os
import sys
from functools import lru_cache
from pathlib import Path


PLUGIN_ENV = "SUNREI_VIDEO_ANALYSIS_PLUGIN"
VENDORED_SKILL = Path(__file__).resolve().parents[3] / ".agents" / "skills" / "video-analysis"
REQUIRED_FILES = ("SKILL.md", "scripts/video_evidence.py", "references/analysis.json")
SETUP = (
    f"Restore the vendored skill at {VENDORED_SKILL}, or set {PLUGIN_ENV} to a "
    "video-analysis plugin root or skill directory."
)


def _resolve_override(path):
    root = Path(path).expanduser().resolve()
    manifest_path = root / "plugin.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise RuntimeError(f"Cannot read plugin.json at {root}. {SETUP}") from error
        if manifest.get("name") != "video-analysis":
            raise RuntimeError(f"No video-analysis plugin at {root}. {SETUP}")
        return root / "skills" / "video-analysis"
    return root


@lru_cache(maxsize=1)
def skill_directory():
    override = os.environ.get(PLUGIN_ENV)
    skill = _resolve_override(override) if override else VENDORED_SKILL.resolve()
    missing = [rel for rel in REQUIRED_FILES if not (skill / rel).is_file()]
    if missing:
        raise RuntimeError(
            f"Incomplete video-analysis skill at {skill} (missing {', '.join(missing)}). {SETUP}"
        )
    return skill


if __name__ == "__main__":
    try:
        print(skill_directory())
    except RuntimeError as error:
        sys.exit(str(error))
