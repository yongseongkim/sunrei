"""Unit tests for .agents/hooks/permissions_hook.py."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOK_DIR))
import permissions_hook as hook  # noqa: E402


class PermissionsHookTests(unittest.TestCase):
    def setUp(self):
        self.allow, self.ask, self.deny = hook.load_command_rules()

    def test_repo_settings_load_cleanly(self):
        self.assertIn("git status", self.allow)
        self.assertIn("git push", self.ask)
        self.assertIn("rm -rf", self.deny)
        self.assertIn("kubectl apply", self.deny)

    def test_allow_simple_and_chained(self):
        res = hook.evaluate_command("git status -s && git diff --stat", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "auto_approve")

    def test_allow_cd_and_gradle_or_pnpm(self):
        res = hook.evaluate_command("cd sunrei-server && ./gradlew test", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "auto_approve")

    def test_allow_absolute_repo_script_path(self):
        abs_script = str(hook.REPO_ROOT / ".claude/scripts/youtube/fetch_info.py")
        res = hook.evaluate_command(f"python3 {abs_script} abc123", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "auto_approve")

    def test_allows_all_vendored_video_analysis_scripts(self):
        commands = [
            "python3 .agents/skills/video-analysis/scripts/verify_markdown.py summary.md --duration 180",
            "uv run --with mlx-whisper python .agents/skills/video-analysis/scripts/transcribe.py in.mp4 asr.json",
            "swift .agents/skills/video-analysis/scripts/ocr.swift frames 1 ocr.jsonl ko-KR,en-US",
        ]
        for cmd in commands:
            with self.subTest(cmd=cmd):
                res = hook.evaluate_command(cmd, self.allow, self.ask, self.deny)
                self.assertEqual(res.get("decision"), "auto_approve")

    def test_deny_overrides_allow_in_chain(self):
        res = hook.evaluate_command("git status && rm -rf /tmp/foo", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "deny")

    def test_deny_kubectl_apply(self):
        res = hook.evaluate_command("kubectl apply -f secret.yaml", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "deny")

    def test_ask_overrides_allow_in_chain(self):
        res = hook.evaluate_command("git status && git push origin main", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "ask")

    def test_ask_for_prod_write_scripts(self):
        res = hook.evaluate_command(
            "python3 .claude/scripts/youtube/create_sunrei.py --prod",
            self.allow,
            self.ask,
            self.deny,
        )
        self.assertEqual(res.get("decision"), "ask")

    def test_ingest_workspace_read_allowed_and_sync_closures_asks(self):
        res_allow = hook.evaluate_command(
            "uv run python .claude/scripts/youtube/ingest_workspace.py status PL1",
            self.allow,
            self.ask,
            self.deny,
        )
        self.assertEqual(res_allow.get("decision"), "auto_approve")
        res_ask = hook.evaluate_command(
            "uv run python .claude/scripts/youtube/ingest_workspace.py sync-closures PL1 --sunreis SR1 --commit",
            self.allow,
            self.ask,
            self.deny,
        )
        self.assertEqual(res_ask.get("decision"), "ask")

    def test_unknown_command_in_chain_not_auto_approved(self):
        res = hook.evaluate_command("git status && python3 evil.py", self.allow, self.ask, self.deny)
        self.assertEqual(res, {})

    def test_blocks_auto_approve_on_command_substitution(self):
        res = hook.evaluate_command("git status $(whoami)", self.allow, self.ask, self.deny)
        self.assertEqual(res, {})

    def test_blocks_auto_approve_on_backticks(self):
        res = hook.evaluate_command("git status `whoami`", self.allow, self.ask, self.deny)
        self.assertEqual(res, {})

    def test_blocks_auto_approve_on_hijack_env(self):
        res = hook.evaluate_command("GIT_SSH_COMMAND=/tmp/x.sh git status", self.allow, self.ask, self.deny)
        self.assertEqual(res, {})

    def test_blocks_auto_approve_on_git_dash_c(self):
        res = hook.evaluate_command("git -c core.pager=sh status", self.allow, self.ask, self.deny)
        self.assertEqual(res, {})

    def test_blocks_auto_approve_on_output_redirect(self):
        res = hook.evaluate_command("git status > /tmp/out.txt", self.allow, self.ask, self.deny)
        self.assertEqual(res, {})

    def test_allows_harmless_stderr_redirect(self):
        res = hook.evaluate_command("git status 2>/dev/null", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "auto_approve")
        res2 = hook.evaluate_command("python3 -m unittest 2>&1", self.allow, self.ask, self.deny)
        self.assertEqual(res2.get("decision"), "auto_approve")

    def test_blocks_stderr_file_redirect(self):
        res = hook.evaluate_command("git status 2>/tmp/out.txt", self.allow, self.ask, self.deny)
        self.assertEqual(res, {})

    def test_blocks_path_traversal_spoofing(self):
        res = hook.evaluate_command(
            "python3 .claude/scripts/youtube/../../../tmp/evil.py",
            self.allow,
            self.ask,
            self.deny,
        )
        self.assertEqual(res, {})

    def test_deny_still_triggers_with_command_substitution(self):
        res = hook.evaluate_command("rm -rf $(pwd)", self.allow, self.ask, self.deny)
        self.assertEqual(res.get("decision"), "deny")

    def test_local_settings_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "agy-settings.json"
            local = Path(tmp) / "agy-settings.local.json"
            base.write_text(json.dumps({"permissions": {"allow": ["command(git status)"]}}), encoding="utf-8")
            local.write_text(json.dumps({"permissions": {"allow": ["command(echo hi)"]}}), encoding="utf-8")
            allow, ask, deny = hook.load_command_rules((base, local))
            self.assertEqual(
                hook.evaluate_command("echo hi there", allow, ask, deny).get("decision"),
                "auto_approve",
            )

    def test_cli_stdin_stdout_contract(self):
        payload = {
            "hookEventName": "PreToolUse",
            "toolCall": {
                "id": "t1",
                "name": "run_command",
                "args": {"CommandLine": "git diff --stat", "BypassSandbox": False},
            },
        }
        proc = subprocess.run(
            [sys.executable, str(HOOK_DIR / "permissions_hook.py")],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out.get("decision"), "auto_approve")


if __name__ == "__main__":
    unittest.main()
