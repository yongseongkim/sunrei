import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evidence_timeline import build_timeline
from video_analysis_plugin import PLUGIN_ENV, VENDORED_SKILL, skill_directory


class VendoredSkillTests(unittest.TestCase):
    def setUp(self):
        skill_directory.cache_clear()
        self.addCleanup(skill_directory.cache_clear)

    def test_default_uses_vendored_skill_inside_repo(self):
        with patch.dict(os.environ, {PLUGIN_ENV: ""}):
            skill = skill_directory()
            self.assertEqual(skill, VENDORED_SKILL.resolve())
            for rel in ("references/profiles.md", "scripts/contact_sheet.py", "scripts/verify_markdown.py"):
                self.assertTrue((skill / rel).is_file(), f"Missing vendored asset: {rel}")

    def test_vendored_skill_includes_v1_1_1_guidance(self):
        with patch.dict(os.environ, {PLUGIN_ENV: ""}):
            skill = skill_directory()
            skill_md = (skill / "SKILL.md").read_text(encoding="utf-8")
            collection_md = (skill / "references/collection.md").read_text(encoding="utf-8")
            self.assertIn("speaker-unresolved", skill_md)
            self.assertIn("Tag a fact `frame` only at a time whose image you opened", skill_md)
            self.assertIn("youtube:player_client=mweb", collection_md)
            self.assertIn("mlx-community/whisper-large-v3-turbo", collection_md)
            self.assertIn("Proof of Origin", collection_md)

    def test_override_accepts_plugin_root_or_skill_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "video-analysis"
            skill = root / "skills/video-analysis"
            (skill / "scripts").mkdir(parents=True)
            (skill / "references").mkdir(parents=True)
            (skill / "SKILL.md").touch()
            (skill / "scripts/video_evidence.py").touch()
            (skill / "references/analysis.json").touch()
            (root / "plugin.json").write_text(json.dumps({"name": "video-analysis"}))
            with patch.dict(os.environ, {PLUGIN_ENV: str(root)}):
                self.assertEqual(skill_directory(), skill)
            skill_directory.cache_clear()
            with patch.dict(os.environ, {PLUGIN_ENV: str(skill)}):
                self.assertEqual(skill_directory(), skill)

    def test_override_rejects_incomplete_or_wrong_plugin(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "broken"
            skill = root / "skills/video-analysis"
            (skill / "scripts").mkdir(parents=True)
            (skill / "SKILL.md").touch()
            (skill / "scripts/video_evidence.py").touch()
            (root / "plugin.json").write_text(json.dumps({"name": "video-analysis"}))
            with patch.dict(os.environ, {PLUGIN_ENV: str(root)}):
                with self.assertRaisesRegex(RuntimeError, "references/analysis.json"):
                    skill_directory()
            skill_directory.cache_clear()
            (root / "plugin.json").write_text(json.dumps({"name": "other-plugin"}))
            with patch.dict(os.environ, {PLUGIN_ENV: str(root)}):
                with self.assertRaisesRegex(RuntimeError, "No video-analysis plugin"):
                    skill_directory()


class GeneralVideoAnalysisTests(unittest.TestCase):
    def test_vtt_word_timed_asr_and_frame_ocr_preserve_sources_and_unknown_time(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            (run / "captions.vtt").write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nStart\n")
            (run / "asr.json").write_text(json.dumps({"segments": [
                {"start": 0, "end": 1, "text": "Start", "words": []},
                {"text": "undated"},
            ]}))
            (run / "ocr.jsonl").write_text('{"time":0.5,"lines":[{"text":"−1.5%","confidence":0.98}]}\n')
            result = build_timeline(run, "demo")
            self.assertEqual([(e["source"], e["startSeconds"], e["text"]) for e in result["events"]],
                             [("transcript", 0, "Start"), ("ocr", 0.5, "−1.5%")])
            self.assertEqual(result["sources"]["whisper"]["duplicateOf"], "transcript")
            self.assertEqual(result["sources"]["whisper"]["untimedSegmentCount"], 1)
            (run / "ocr.jsonl").write_text('broken\n')
            partial = build_timeline(run, "demo")
            self.assertEqual(partial["sources"]["ocr"]["status"], "error")
            self.assertEqual(len(partial["events"]), 1)

    @unittest.skipUnless(shutil.which("ffmpeg"), "frame inspection requires ffmpeg")
    def test_selected_frames_use_playback_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            media = run / "example.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:r=10:d=1",
                            "-c:v", "ffv1", str(media)], check=True)
            result = subprocess.run(
                [sys.executable, str(skill_directory() / "scripts/inspect_frames.py"), str(media),
                 "--at", "0", "0.31", "0.32", "1", "--question", "What changes?",
                 "--out", str(run / "visual")], check=True, capture_output=True, text=True,
            )
            manifest = Path(result.stdout.strip())
            frames = json.loads(manifest.read_text())["frames"]
            self.assertEqual([f.get("timeSeconds") for f in frames], [0, 0.4, 0.4, None])
            self.assertEqual(frames[1]["image"], frames[2]["image"])
            self.assertTrue((manifest.parent / frames[1]["image"]).is_file())
            self.assertEqual(frames[-1]["status"], "outside-video-frames")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "crop test requires ffmpeg and ffprobe")
    def test_selected_frames_crop_records_normalized_box_and_crops_dimensions(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            media = run / "crop.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=100x80:r=10:d=1",
                            "-c:v", "ffv1", str(media)], check=True)
            result = subprocess.run(
                [sys.executable, str(skill_directory() / "scripts/inspect_frames.py"), str(media),
                 "--at", "0", "--crop", "0.25,0.5,0.5,0.25", "--question", "Read lower-third sign",
                 "--out", str(run / "visual")], check=True, capture_output=True, text=True,
            )
            manifest = Path(result.stdout.strip())
            report = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(report["crop"], {"x": 0.25, "y": 0.5, "width": 0.5, "height": 0.25})
            image = manifest.parent / report["frames"][0]["image"]
            dims = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", str(image)],
                text=True,
            ).strip()
            self.assertEqual(dims, "50x20")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "contact sheet requires ffmpeg and ffprobe")
    def test_contact_sheet_generates_tiled_sheet_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            media = run / "cuts.mkv"
            subprocess.run([
                "ffmpeg", "-v", "error",
                "-f", "lavfi", "-i", "color=c=red:s=64x36:r=10:d=2",
                "-f", "lavfi", "-i", "color=c=blue:s=64x36:r=10:d=2",
                "-f", "lavfi", "-i", "color=c=green:s=64x36:r=10:d=2",
                "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0",
                "-c:v", "ffv1", str(media),
            ], check=True)
            result = subprocess.run(
                [sys.executable, str(skill_directory() / "scripts/contact_sheet.py"), str(media),
                 "--scene-threshold", "0.35", "--offset", "1.0", "--min-gap", "0.5",
                 "--cols", "2", "--rows", "2", "--tile-width", "120",
                 "--out", str(run / "visual")], check=True, capture_output=True, text=True,
            )
            manifest = Path(result.stdout.strip())
            report = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(report["mode"], "scene")
            self.assertEqual([round(c, 1) for c in report["cuts"]], [2.0, 4.0])
            self.assertEqual(len(report["sheets"]), 1)
            self.assertEqual(len(report["sheets"][0]["cells"]), 3)
            sheet_image = manifest.parent / report["sheets"][0]["image"]
            self.assertTrue(sheet_image.is_file())

    def test_verify_markdown_audits_timestamps_duration_and_list_continuity(self):
        script = skill_directory() / "scripts/verify_markdown.py"
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            good_md = run / "good.md"
            good_md.write_text(
                "1. 첫 번째 장소 [01:05](https://www.youtube.com/watch?v=demo&t=65)\n"
                "2. 두 번째 장소 [02:30](https://www.youtube.com/watch?v=demo&t=150)\n",
                encoding="utf-8",
            )
            ok_res = subprocess.run(
                [sys.executable, str(script), str(good_md), "--duration", "300", "--expected-count", "2", "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(ok_res.returncode, 0, msg=ok_res.stdout + ok_res.stderr)
            self.assertTrue(json.loads(ok_res.stdout)["ok"])

            bad_md = run / "bad.md"
            bad_md.write_text(
                "1. 첫 번째 장소 [01:05](https://www.youtube.com/watch?v=demo&t=90)\n"
                "3. 건너뛴 장소 [06:00](https://www.youtube.com/watch?v=demo&t=360)\n",
                encoding="utf-8",
            )
            bad_res = subprocess.run(
                [sys.executable, str(script), str(bad_md), "--duration", "300", "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(bad_res.returncode, 1)
            codes = {issue["code"] for issue in json.loads(bad_res.stdout)["issues"]}
            self.assertTrue({"timestamp-mismatch", "timestamp-exceeds-duration", "list-index-gap"}.issubset(codes))
