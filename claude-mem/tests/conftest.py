"""Guards for claude-mem tests (separate from the repo suite)."""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab" / "tests"))
import protected_writes  # noqa: E402 - lab/tests/protected_writes.py, shared with the lab suite
from memload import launcher as _launcher  # noqa: E402

# The user's real Claude files, from the real home, taken before any test points HOME elsewhere.
PROTECTED = list(_launcher.PROTECTED)

# Block network: same spirit as claude-clp/tests/conftest.py
_real_connect = socket.socket.connect


def _blocked_connect(self, address):  # noqa: ANN001
    raise RuntimeError(f"claude-mem tests are offline; refused connect to {address!r}")


@pytest.fixture(autouse=True)
def _no_writes_to_real_claude_files():
    """No test may write the user's real Claude files; see lab/tests/protected_writes.py for how writes are seen."""
    with protected_writes.recording(PROTECTED) as writes:
        yield
    assert writes == [], f"a test wrote the user's real Claude files: {writes}"


@pytest.fixture(autouse=True)
def _keep_model_catalog(tmp_path, monkeypatch):
    """The lab's model sync writes what it learns to the runtime catalog (CLAUDE_LAB_MODEL_CATALOG), never to
    the tracked lab/plugin/hooks/model-catalog.js. Point it at a temporary file, so a test run neither writes
    the real ~/.clp/model-catalog.json nor reads one, and check the tracked catalog is left as it was."""
    path = Path(__file__).resolve().parents[2] / "lab" / "plugin" / "hooks" / "model-catalog.js"
    monkeypatch.setenv("CLAUDE_LAB_MODEL_CATALOG", str(tmp_path / "runtime-model-catalog.json"))
    before = path.read_bytes() if path.is_file() else None
    yield
    after = path.read_bytes() if path.is_file() else None
    assert after == before, "a test rewrote the tracked lab/plugin/hooks/model-catalog.js"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    yield


@pytest.fixture(autouse=True)
def _mock_native_claude_metadata(monkeypatch):
    """Unit tests never launch Claude, even for metadata; unexpected calls fail."""
    import subprocess
    from pathlib import Path
    real_run = subprocess.run
    def guarded_run(args, *a, **kw):
        name = Path(str(args[0])).name.lower().removesuffix(".exe").removesuffix(".cmd") if isinstance(args, (list, tuple)) and args else ""
        if name == "codex":
            if list(args[1:]) == ["--version"]:
                return subprocess.CompletedProcess(args, 0, "codex-cli 0.169.0\n", "")
            raise AssertionError("Unit tests must not launch Codex")
        if name == "agy":
            if list(args[1:]) == ["--version"]:
                return subprocess.CompletedProcess(args, 0, "1.5.25\n", "")
            if list(args[1:]) == ["models"]:
                return subprocess.CompletedProcess(args, 0, AGY_MODELS_TEXT[0], "")
            if list(args[1:]) == ["usage", "--json"]:
                return subprocess.CompletedProcess(args, 0, AGY_USAGE_TEXT[0], "")
            raise AssertionError("Unit tests must not start an agy session")
        if name == "claude":
            # A Claude Code with Code Mode (2.1.323+); tests of the version check stub an older one themselves.
            if list(args[1:]) == ["--version"]:
                return subprocess.CompletedProcess(args, 0, "2.1.328 (Claude Code)\n", "")
            if list(args[1:]) == ["--help"]:
                return subprocess.CompletedProcess(args, 0, 'model aliases: "sonnet", "opus", "fable"\n', "")
            raise AssertionError("Unit tests must not launch Claude sessions")
        return real_run(args, *a, **kw)
    monkeypatch.setattr(subprocess, "run", guarded_run)
    yield


CODEX_MODELS = {"fetched_at": "2026-12-22T00:00:00Z", "client_version": "0.169.0", "models": [
    {"slug": "gpt-6.3-astra", "display_name": "GPT-6.3-Astra", "visibility": "list",
     "supported_reasoning_levels": [{"effort": e} for e in ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")]},
    {"slug": "gpt-6.2-sol", "display_name": "GPT-6.2-Sol", "visibility": "list",
     "supported_reasoning_levels": [{"effort": e} for e in ("low", "medium", "high", "xhigh", "max", "ultra")]},
    {"slug": "gpt-6.2-astra", "display_name": "GPT-6.2-Astra", "visibility": "list",
     "supported_reasoning_levels": [{"effort": e} for e in ("low", "medium", "high", "xhigh", "max", "ultra")]},
    {"slug": "gpt-6-luna", "display_name": "GPT-6-Luna", "visibility": "list",
     "supported_reasoning_levels": [{"effort": e} for e in ("low", "medium", "high", "xhigh", "max")]},
    {"slug": "codex-auto-review", "display_name": "Codex Auto Review", "visibility": "hide", "supported_reasoning_levels": []},
]}


@pytest.fixture(autouse=True)
def _codex_sandbox(monkeypatch, tmp_path_factory):
    """A private CODEX_HOME with a model list, and a stub `codex` on PATH that refuses to run.
    Tests never touch ~/.codex and never start Codex."""
    import json
    home = tmp_path_factory.mktemp("codex-home")
    (home / "models_cache.json").write_text(json.dumps(CODEX_MODELS))
    bin_dir = tmp_path_factory.mktemp("codex-bin")
    if os.name == "nt":  # Windows finds a program on PATH by its extension
        (bin_dir / "codex.cmd").write_text("@echo stub codex: not for running 1>&2\r\n@exit /b 1\r\n")
    else:
        stub = bin_dir / "codex"
        stub.write_text("#!/bin/sh\necho 'stub codex: not for running' >&2\nexit 1\n")
        stub.chmod(0o755)
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.delenv("ALNAIR_GPT_MODEL", raising=False)
    monkeypatch.delenv("CODEX_API_KEY", raising=False)

    def no_exec(*a, **kw):
        raise AssertionError("Unit tests must not exec a session")
    monkeypatch.setattr(os, "execve", no_exec)
    import subprocess
    # On Windows a session starts as a child process (native.run_session calls subprocess.call), so a call whose
    # program is Claude Code or Codex is refused too.
    real_call = subprocess.call

    def call(args, *rest, **kwargs):
        first = args[0] if isinstance(args, (list, tuple)) and args else args
        if str(first).replace("\\", "/").rsplit("/", 1)[-1].lower().split(".")[0] in ("claude", "codex", "agy"):
            raise AssertionError("a test must not start a Claude or Codex session")
        return real_call(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "call", call)
    yield home


# What `agy models` prints (the first line goes to stdout too). A test can swap AGY_MODELS_TEXT[0] for another list.
AGY_MODELS = """Fetching available models...
gemini-4-neon-high\tGemini 4 Neon (High)
gemini-4-neon-xhigh\tGemini 4 Neon (XHigh)
gemini-4-neon-medium\tGemini 4 Neon (Medium)
gemini-4-neon-low\tGemini 4 Neon (Low)
gemini-4-carbon-medium\tGemini 4 Carbon (Medium)
gemini-4-carbon-high\tGemini 4 Carbon (High)
gemini-4-carbon-low\tGemini 4 Carbon (Low)
gemini-4-hydrogen-high\tGemini 4 Hydrogen (High)
gemini-pro-orchestrator\tOrchestrator (Carbon)
claude-opus-5-5-high\tClaude Opus 5.5 (High)
"""
AGY_MODELS_TEXT = [AGY_MODELS]


def agy_usage(five_hour: float = 0.81, weekly: float = 0.88) -> str:
    """What `agy usage --json` prints on a signed-in Google AI plan (shape from agy 1.5.25, trimmed)."""
    import json
    buckets = [{"id": "gemini-weekly", "name": "Weekly Limit Remaining", "window": "weekly", "remaining_fraction": weekly,
                "reset_time": "2026-12-14T04:18:42Z"},
               {"id": "gemini-5h", "name": "Five Hour Limit Remaining", "window": "5h", "remaining_fraction": five_hour,
                "reset_time": "2026-12-08T00:15:15Z"}]
    return json.dumps({"conversation_id": "", "status": "SUCCESS", "response": "Gemini Models\t...\n",
                       "command": {"name": "usage", "data": {"groups": [{"name": "Gemini Models", "buckets": buckets}]}}})


AGY_USAGE_TEXT = [agy_usage()]


@pytest.fixture(autouse=True)
def _agy_sandbox(monkeypatch, tmp_path_factory):
    """A private ~/.gemini and Gemini model catalog, and a stub `agy` on PATH that must never run (the guarded
    subprocess.run above answers --version and models). Tests never touch ~/.gemini or ~/.clp."""
    AGY_MODELS_TEXT[0] = AGY_MODELS
    AGY_USAGE_TEXT[0] = agy_usage()
    home = tmp_path_factory.mktemp("gemini-home")
    bin_dir = tmp_path_factory.mktemp("agy-bin")
    if os.name == "nt":
        (bin_dir / "agy.cmd").write_text("@echo stub agy: not for running 1>&2\r\n@exit /b 1\r\n")
    else:
        stub = bin_dir / "agy"
        stub.write_text("#!/bin/sh\necho 'stub agy: not for running' >&2\nexit 1\n")
        stub.chmod(0o755)
    monkeypatch.setenv("ALNAIR_GEMINI_HOME", str(home))
    monkeypatch.setenv("ALNAIR_GEMINI_CATALOG", str(tmp_path_factory.mktemp("gemini-catalog") / "gemini-model-catalog.json"))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    for key in ("ALNAIR_GEMINI_MODEL", "ALNAIR_GEMINI_PREFLIGHT", "ALNAIR_CODE_MODE", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                "AGY_ADC_AUTH"):
        monkeypatch.delenv(key, raising=False)
    yield home
