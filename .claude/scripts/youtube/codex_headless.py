"""Run Codex headlessly with structured output and no ingest credentials."""

import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import contextmanager
from pathlib import Path

SECRET_ENV_NAMES = {
    "ANTHROPIC_API_KEY",
    "AUTH_JWT_SECRET",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CODEX_API_KEY",
    "FACEBOOK_APP_SECRET",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GOOGLE_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GOOGLE_MAPS_API_KEY",
    "INSTAGRAM_ACCESS_TOKEN",
    "INSTAGRAM_USER_ID",
    "KUBECONFIG",
    "OPENAI_API_KEY",
    "SUNREI_ADMIN_TOKEN",
    "YOUTUBE_API_KEY",
}
SECRET_ENV_PREFIXES = (
    "ANTHROPIC_",
    "AWS_",
    "FACEBOOK_",
    "GOOGLE_",
    "INSTAGRAM_",
    "SOPS_",
    "SUNREI_",
    "YOUTUBE_",
)


def read_json(path):
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)


@contextmanager
def scrubbed_environment():
    """Hide ingest credentials from os.environ while the Codex runtime starts.

    The SDK copies os.environ into the runtime process and can only add variables,
    so secrets are removed for the duration of the launch and restored afterward.
    """
    removed = {
        name: os.environ.pop(name)
        for name in list(os.environ)
        if name in SECRET_ENV_NAMES or name.startswith(SECRET_ENV_PREFIXES)
    }
    try:
        yield
    finally:
        os.environ.update(removed)


def parse_final_response(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    value = json.loads(text)
    if not isinstance(value, dict):
        raise RuntimeError("codex returned a non-object JSON value")
    return value


def run_structured(prompt, schema_file, model=None, timeout=900, temp_prefix="sunrei-codex-"):
    """Return the JSON object from an isolated, read-only Codex SDK turn."""
    from openai_codex import ApprovalMode, Codex, CodexConfig, Sandbox

    schema_file = Path(schema_file).resolve()
    if not schema_file.is_file():
        raise FileNotFoundError(schema_file)
    schema = read_json(schema_file)

    with tempfile.TemporaryDirectory(prefix=temp_prefix) as temp_dir:
        # 개발자 config.toml의 MCP 서버가 추출 스레드에 붙지 않도록 비운다.
        config = CodexConfig(cwd=temp_dir, config_overrides=("mcp_servers={}",))
        with scrubbed_environment():
            codex = Codex(config)
        with codex:
            thread = codex.thread_start(
                approval_mode=ApprovalMode.deny_all,
                cwd=temp_dir,
                ephemeral=True,
                model=model,
                sandbox=Sandbox.read_only,
            )
            turn = thread.turn(prompt, output_schema=schema)
            # SDK에는 turn timeout이 없다.
            # 시간이 지나면 interrupt하고, with를 빠져나가면 runtime이 멈춘다.
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                result = pool.submit(turn.run).result(timeout=timeout)
            except FutureTimeout:
                try:
                    turn.interrupt()
                except Exception:  # noqa: BLE001
                    pass
                raise RuntimeError(f"codex turn timed out after {timeout}s") from None
            except Exception as error:  # noqa: BLE001
                message = str(error)
                if "not supported" in message.lower() and "model" in message.lower():
                    raise RuntimeError(
                        f"codex model rejected ({model or 'default from ~/.codex/config.toml'}): "
                        f"{message} (set CODEX_MODEL or --model, or switch STRUCTURED_AGENTS)"
                    ) from None
                raise RuntimeError(f"codex turn failed: {message}") from None
            finally:
                pool.shutdown(wait=False)
    try:
        return parse_final_response(result.final_response)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"codex returned invalid JSON: {error}") from None
