#!/usr/bin/env python3
"""Antigravity PreToolUse hook enforcing project-level permissions in .agents/agy-settings.json.

Loads `.agents/agy-settings.json` (and optional `.agents/agy-settings.local.json`)
and evaluates `run_command` tool calls with strict Deny > Ask > Allow precedence.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = AGENTS_DIR.parent
SETTINGS_FILES = (
    AGENTS_DIR / "agy-settings.json",
    AGENTS_DIR / "agy-settings.local.json",
)

COMMAND_RULE_RE = re.compile(r"^command\((.+)\)$")
ENV_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")

HIJACK_ENV_EXACT = frozenset({
    "PATH",
    "HOME",
    "BASH_ENV",
    "ENV",
    "IFS",
    "GIT_SSH_COMMAND",
    "GIT_EXTERNAL_DIFF",
    "NODE_OPTIONS",
    "PYTHONPATH",
    "PYTHONHOME",
    "LESSOPEN",
})
HIJACK_ENV_PREFIXES = ("LD_", "DYLD_", "GIT_CONFIG")

CHAIN_OPERATORS = frozenset({"&&", "||", ";", "|"})
SAFE_REDIR_RE = re.compile(r"^(?:2>&1|2>/dev/null|1>/dev/null|>/dev/null)$")


def load_command_rules(
    settings_files: tuple[Path, ...] = SETTINGS_FILES,
) -> tuple[list[str], list[str], list[str]]:
    """Return (allow, ask, deny) command rule targets from settings files."""
    allow: list[str] = []
    ask: list[str] = []
    deny: list[str] = []
    for path in settings_files:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        perms = data.get("permissions") or {}
        for bucket, dest in (("allow", allow), ("ask", ask), ("deny", deny)):
            for rule in perms.get(bucket) or []:
                if not isinstance(rule, str):
                    continue
                m = COMMAND_RULE_RE.match(rule.strip())
                if m:
                    dest.append(m.group(1))
    return allow, ask, deny


def has_unsafe_shell_constructs(cmd: str) -> bool:
    """Detect shell constructs that can hide arbitrary execution behind a prefix."""
    if "\n" in cmd or "\r" in cmd:
        return True
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if escaped:
            escaped = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            escaped = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            i += 1
            continue
        if not in_single:
            nxt = cmd[i : i + 2]
            if ch == "`" or nxt in ("$(", "<(", ">("):
                return True
            if not in_double and ch in ("{", "}"):
                return True
        i += 1
    return in_single or in_double


def split_subcommands(cmd: str) -> tuple[list[list[str]], bool]:
    """Split a POSIX command string into subcommand token lists.

    Returns (subcommands, has_unsafe_redirection). Raises ValueError on parse failure.
    """
    lexer = shlex.shlex(cmd, posix=True, punctuation_chars="|&;<>")
    lexer.whitespace_split = True
    raw_tokens = list(lexer)
    if not raw_tokens:
        return [], False

    subcommands: list[list[str]] = []
    current: list[str] = []
    unsafe_redir = False

    i = 0
    while i < len(raw_tokens):
        tok = raw_tokens[i]
        if tok in CHAIN_OPERATORS:
            if not current:
                raise ValueError("Empty subcommand in chain")
            subcommands.append(current)
            current = []
            i += 1
            continue
        if tok == "&":
            # Backgrounding operator: never auto-approve
            unsafe_redir = True
            if current:
                subcommands.append(current)
                current = []
            i += 1
            continue
        # Handle fd-prefixed safe redirections: `2>&1`, `2>/dev/null`, `1>/dev/null`
        if tok in ("1", "2") and i + 2 < len(raw_tokens):
            op, target = raw_tokens[i + 1], raw_tokens[i + 2]
            if tok == "2" and op == ">&" and target == "1":
                i += 3
                continue
            if op == ">" and target == "/dev/null":
                i += 3
                continue
            if op in (">", ">>", ">|", ">&"):
                unsafe_redir = True
                i += 3
                continue
        if SAFE_REDIR_RE.match(tok):
            i += 1
            continue
        if tok in (">", ">>", "<", ">|", "&>", "&>>", ">&", "1>", "2>", "2>>", "1>>"):
            if tok in ("2>", "1>", ">") and i + 1 < len(raw_tokens) and raw_tokens[i + 1] == "/dev/null":
                i += 2
                continue
            unsafe_redir = True
            i += 2
            continue
        if any(c in tok for c in (">", "<")) and not tok.startswith("-"):
            if not SAFE_REDIR_RE.match(tok):
                unsafe_redir = True
            i += 1
            continue
        current.append(tok)
        i += 1

    if current:
        subcommands.append(current)
    return subcommands, unsafe_redir


def normalize_subcommand(
    tokens: list[str],
    repo_root: Path = REPO_ROOT,
) -> tuple[list[str], bool]:
    """Strip benign leading env assignments and normalize repo-local paths.

    Returns (normalized_tokens, has_unsafe_construct).
    """
    unsafe = False
    idx = 0
    while idx < len(tokens):
        m = ENV_ASSIGN_RE.match(tokens[idx])
        if not m:
            break
        var = m.group(1)
        if var in HIJACK_ENV_EXACT or var.startswith(HIJACK_ENV_PREFIXES):
            unsafe = True
        idx += 1

    core = tokens[idx:]
    if not core:
        return [], True

    # Block git -c / tar --to-command style subcommand execution flags from auto_approve
    if core[0] == "git" and "-c" in core[1:]:
        unsafe = True
    if core[0] == "tar" and any(t == "--to-command" or t.startswith("--to-command=") for t in core[1:]):
        unsafe = True

    # Normalize absolute paths inside repo_root to repo-relative paths for script matching
    resolved_root = repo_root.resolve()
    normalized: list[str] = []
    for tok in core:
        if tok.startswith(str(resolved_root) + "/"):
            try:
                rel = Path(tok).resolve().relative_to(resolved_root)
                normalized.append(rel.as_posix())
                continue
            except ValueError:
                unsafe = True
        elif tok.startswith("./") and "/" in tok[2:]:
            # Keep ./gradlew, ./scripts/... as-is, but catch traversal like ./.claude/../../etc
            if ".." in Path(tok).parts:
                unsafe = True
        elif ".." in Path(tok).parts and tok.startswith((".claude/", ".agents/", "scripts/")):
            unsafe = True
        normalized.append(tok)

    return normalized, unsafe


def match_rule(rule_target: str, subcmd_tokens: list[str], raw_subcmd: str) -> bool:
    """Match an Antigravity command(...) target against a subcommand."""
    if rule_target == "*":
        return True
    if rule_target.startswith("regex:"):
        pattern = rule_target[len("regex:") :]
        try:
            return re.fullmatch(pattern, raw_subcmd) is not None
        except re.error:
            return False
    rule_tokens = shlex.split(rule_target)
    if not rule_tokens or len(subcmd_tokens) < len(rule_tokens):
        return False
    return subcmd_tokens[: len(rule_tokens)] == rule_tokens


def evaluate_command(
    cmd: str,
    allow: list[str],
    ask: list[str],
    deny: list[str],
    repo_root: Path = REPO_ROOT,
) -> dict[str, str]:
    """Evaluate a command line and return the PreToolUse hook decision payload."""
    if not cmd or not cmd.strip():
        return {}

    unsafe_raw = has_unsafe_shell_constructs(cmd)
    try:
        raw_subcommands, unsafe_redir = split_subcommands(cmd)
    except ValueError:
        # Even if shlex fails, still check raw deny rules by simple prefix
        stripped = cmd.strip()
        for rule in deny:
            if not rule.startswith("regex:") and (stripped == rule or stripped.startswith(rule + " ")):
                return {
                    "decision": "deny",
                    "reason": f"Blocked by project permissions (.agents/agy-settings.json): command({rule})",
                }
        return {}

    if not raw_subcommands:
        return {}

    normalized_subs: list[tuple[list[str], str, bool]] = []
    for raw_tokens in raw_subcommands:
        norm, unsafe_sub = normalize_subcommand(raw_tokens, repo_root=repo_root)
        normalized_subs.append((norm, " ".join(norm), unsafe_sub))

    # 1. Deny always wins (even when unsafe constructs are present)
    for norm, raw_sub, _ in normalized_subs:
        if not norm:
            continue
        for rule in deny:
            if match_rule(rule, norm, raw_sub):
                return {
                    "decision": "deny",
                    "reason": f"Blocked by project permissions (.agents/agy-settings.json): command({rule})",
                }

    # 2. Ask takes precedence over Allow
    for norm, raw_sub, _ in normalized_subs:
        if not norm:
            continue
        for rule in ask:
            if match_rule(rule, norm, raw_sub):
                return {
                    "decision": "ask",
                    "reason": f"Requires confirmation per project permissions (.agents/agy-settings.json): command({rule})",
                }

    # 3. Auto-approve only when syntax is safe and EVERY subcommand matches an Allow rule
    if unsafe_raw or unsafe_redir:
        return {}

    matched_rules: list[str] = []
    for norm, raw_sub, unsafe_sub in normalized_subs:
        if unsafe_sub or not norm:
            return {}
        hit = next((rule for rule in allow if match_rule(rule, norm, raw_sub)), None)
        if hit is None:
            return {}
        matched_rules.append(hit)

    return {
        "decision": "auto_approve",
        "reason": f"Allowed by project permissions (.agents/agy-settings.json): {', '.join(matched_rules)}",
    }


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print("{}")
        return 0

    tool_call = payload.get("toolCall") or {}
    if tool_call.get("name") != "run_command":
        print("{}")
        return 0

    args = tool_call.get("args") or {}
    cmd = args.get("CommandLine") or ""

    try:
        allow, ask, deny = load_command_rules()
    except Exception as exc:
        print(
            json.dumps(
                {
                    "decision": "ask",
                    "reason": f"Could not parse .agents/agy-settings.json ({exc}); falling back to manual confirmation.",
                },
                ensure_ascii=False,
            )
        )
        return 0

    result = evaluate_command(cmd, allow, ask, deny)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
