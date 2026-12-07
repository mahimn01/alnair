"""The Gemini backend (Antigravity CLI): model discovery, aliases, the agent file, the agy command. Never starts agy."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import conftest
from memload import launcher as L

GB = L.load_gemini()
REPO = L.REPO


@pytest.fixture(autouse=True)
def private_state(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(L, "STATE", tmp_path_factory.mktemp("state"))
    monkeypatch.setenv("CLP_STORE", str(tmp_path_factory.mktemp("clp")))


def dry(capsys, *args):
    args = list(args)
    cut = args.index("--") if "--" in args else len(args)
    assert L.main([*args[:cut], "--dry-run", *args[cut:]]) == 0
    return json.loads(capsys.readouterr().out)


def synced():
    assert GB.sync_catalog(force=True)["cached"] is False


def flag(argv, name):
    return argv[argv.index(name) + 1]


# ---- discovery --------------------------------------------------------------------------------------------

def test_agy_models_output_is_parsed_into_families_and_levels():
    models = {m["id"]: m for m in GB.parse_models(conftest.AGY_MODELS)}
    assert "Fetching available models..." not in models
    assert models["gemini-4-carbon-high"] == {"id": "gemini-4-carbon-high", "name": "Gemini 4 Carbon (High)",
                                              "provider": "gemini", "version": "4", "family": "carbon", "level": "high"}
    assert models["gemini-pro-orchestrator"]["provider"] == "gemini" and "family" not in models["gemini-pro-orchestrator"]
    assert models["claude-opus-5-5-high"]["provider"] == "claude"


def test_sync_writes_the_catalog_and_is_cached_for_a_day(monkeypatch):
    first = GB.sync_catalog()
    assert first["cached"] is False and "gemini-4-neon-high" in first["models"]
    data = json.loads(Path(os.environ["ALNAIR_GEMINI_CATALOG"]).read_text())
    assert data["schema"] == 1 and data["agyVersion"] == "1.5.25" and data["models"]["gemini-4-carbon-high"]["family"] == "carbon"
    assert GB.sync_catalog()["cached"] is True


def test_a_new_model_is_picked_up_without_a_code_change():
    synced()
    conftest.AGY_MODELS_TEXT[0] = conftest.AGY_MODELS + "gemini-5-argon-high\tGemini 5 Argon (High)\n"
    result = GB.sync_catalog(force=True)
    assert result["new"] == ["gemini-5-argon-high"]
    assert "argon" in GB.aliases()
    assert GB.resolve_model("argon", sync=False)[0] == "gemini-5-argon-high"


def test_a_failed_check_keeps_the_catalog_there():
    synced()
    conftest.AGY_MODELS_TEXT[0] = "Error: not signed in\n"
    result = GB.sync_catalog(force=True)
    assert "listed nothing" in result["error"] and "gemini-4-carbon-high" in result["models"]
    assert GB.read_catalog()["models"]["gemini-4-carbon-high"]


def test_aliases_resolve_to_the_newest_version_and_high_level():
    models = GB.parse_models(conftest.AGY_MODELS + "gemini-4.5-neon-medium\tGemini 4.5 Neon (Medium)\n")
    assert GB.resolve_alias("carbon", models) == "gemini-4-carbon-high"
    assert GB.resolve_alias("carbon-low", models) == "gemini-4-carbon-low"
    assert GB.resolve_alias("neon", models) == "gemini-4.5-neon-medium"  # the newest version wins over the level
    assert GB.resolve_alias("neon-xhigh", models) == "gemini-4-neon-xhigh"  # a level only an older version has
    assert GB.resolve_alias("carbon-xhigh", models) is None
    assert GB.resolve_alias("argon", models) is None


def test_resolve_checks_ids_and_efforts():
    synced()
    assert GB.resolve_model(None, sync=False) == ("gemini-4-neon-high", None, "listed by agy")
    assert GB.resolve_model("carbon", "high", sync=False) == ("gemini-4-carbon-high", "high", "listed by agy (alias carbon)")
    assert GB.resolve_model("gemini-pro-orchestrator", sync=False)[0] == "gemini-pro-orchestrator"
    with pytest.raises(ValueError, match="doesn't list 'gemini-9-x-high'"):
        GB.resolve_model("gemini-9-x-high", sync=False)
    with pytest.raises(ValueError, match="supports effort"):
        GB.resolve_model("carbon", "ultra", sync=False)
    with pytest.raises(ValueError, match="not a model id"):
        GB.resolve_model("carbon; rm -rf /", sync=False)


def test_without_a_model_list_a_full_id_passes_unchecked_and_an_alias_is_refused():
    assert GB.resolve_model("gemini-4-carbon-high", sync=False)[2].startswith("not checked")
    with pytest.raises(ValueError, match="alnair update"):
        GB.resolve_model("carbon", sync=False)


def test_env_default_model(monkeypatch):
    synced()
    monkeypatch.setenv("ALNAIR_GEMINI_MODEL", "gemini-4-carbon-high")
    assert GB.resolve_model(None, sync=False)[0] == "gemini-4-carbon-high"
    assert GB.resolve_model("gemini", sync=False)[0] == "gemini-4-carbon-high"


# ---- the launcher -----------------------------------------------------------------------------------------

def test_model_gemini_builds_an_interactive_agy_session(capsys, tmp_path):
    synced()
    out = dry(capsys, "--model", "gemini", "--project", str(tmp_path), "fix the failing test")
    argv = out["argv"]
    assert out["backend"] == "gemini" and out["model"] == "gemini-4-neon-high" and out["headless"] is False
    assert Path(argv[0]).stem.lower() == "agy"
    assert flag(argv, "--agent") == "alnair" and flag(argv, "--model") == "gemini-4-neon-high"
    settings = json.loads(flag(argv, "--settings"))
    status = settings.pop("statusLine")
    assert settings == {"useG1Credits": False, "modelProvider": "", "permissions": {
        "allow": ["mcp(alnair_clp/*)", "mcp(alnair_research/*)"]}}
    assert status["type"] == "command" and "gemini_statusline.py --run " in status["command"]
    assert status["command"].endswith(out["sessionId"])
    assert out["routing"] == {"tier": "default", "alias": "neon", "reason": "default route"}
    assert out["codeMode"] == {"requested": True, "source": "default", "active": False, "reason": "agy has no Code Mode"}
    assert flag(argv, "--prompt-interactive") == "fix the failing test"
    assert "--print" not in argv and "--dangerously-skip-permissions" not in argv
    assert out["agent"]["dryRun"] is True and not Path(out["agent"]["path"]).exists()  # a dry run writes nothing


@pytest.mark.parametrize("args,model", [
    (["--model", "carbon"], "gemini-4-carbon-high"),
    (["--backend", "gemini", "--gemini-model", "neon-xhigh"], "gemini-4-neon-xhigh"),
    (["--gemini-model", "gemini-4-hydrogen-high"], "gemini-4-hydrogen-high"),
    (["--backend", "gemini"], "gemini-4-neon-high"),
])
def test_ways_to_pick_a_gemini_model(capsys, tmp_path, args, model):
    synced()
    assert dry(capsys, *args, "--project", str(tmp_path))["model"] == model


def test_family_aliases_become_model_choices_from_the_cached_catalog(capsys):
    synced()
    with pytest.raises(SystemExit):
        L.main(["--help"])
    text = capsys.readouterr().out
    assert "carbon" in text and "neon" in text and "gemini" in text


def test_effort_resume_and_passthrough_reach_agy(capsys, tmp_path):
    synced()
    argv = dry(capsys, "--model", "carbon", "--effort", "xhigh", "--resume", "--project", str(tmp_path), "--", "--mode", "plan")["argv"]
    assert flag(argv, "--effort") == "xhigh" and "--continue" in argv and flag(argv, "--mode") == "plan"
    argv = dry(capsys, "--model", "carbon", "--resume", "abc-123", "--project", str(tmp_path))["argv"]
    assert flag(argv, "--conversation") == "abc-123"


def test_no_research_uses_the_agent_without_the_research_server(capsys, tmp_path):
    synced()
    out = dry(capsys, "--model", "gemini", "--no-research", "--project", str(tmp_path))
    assert flag(out["argv"], "--agent") == "alnair-no-research" and out["research"] is False


def test_print_is_allowed_for_gemini_only(capsys, tmp_path):
    synced()
    out = dry(capsys, "--model", "carbon", "--print", "--output-format", "json", "--project", str(tmp_path), "one line review")
    argv = out["argv"]
    assert out["headless"] is True and flag(argv, "--print") == "one line review" and flag(argv, "--output-format") == "json"
    assert "--prompt-interactive" not in argv
    with pytest.raises(ValueError, match="Headless is disabled"):
        L.main(["--print", "--project", str(tmp_path), "--dry-run", "x"])
    with pytest.raises(ValueError, match="Headless is disabled"):
        L.main(["--model", "gpt", "--print", "--project", str(tmp_path), "--dry-run", "x"])
    with pytest.raises(ValueError, match="needs a prompt"):
        L.main(["--model", "gemini", "--print", "--project", str(tmp_path), "--dry-run"])
    with pytest.raises(ValueError, match="goes with --print"):
        L.main(["--model", "gemini", "--output-format", "json", "--project", str(tmp_path), "--dry-run"])


@pytest.mark.parametrize("extra", [["--model", "x"], ["--print"], ["-phello"], ["--print=json"], ["--settings", "{}"],
                                   ["--agent", "x"], ["--conversation", "x"], ["--remote-agent"], ["usage"], ["-c"]])
def test_passthrough_that_would_bypass_alnair_is_refused(tmp_path, extra):
    synced()
    with pytest.raises(ValueError):
        L.main(["--model", "gemini", "--project", str(tmp_path), "--dry-run", "--", *extra])


@pytest.mark.parametrize("args", [
    ["--model", "gpt", "--gemini-model", "carbon"],
    ["--backend", "codex", "--model", "carbon"],
    ["--backend", "claude", "--model", "carbon"],
    ["--backend", "gemini", "--model", "opus"],
    ["--model", "carbon", "--permission-mode", "acceptEdits"],
    ["--model", "carbon", "--remote-control"],
])
def test_mixed_backends_and_claude_only_options_are_refused(tmp_path, args):
    synced()
    with pytest.raises(ValueError):
        L.main([*args, "--project", str(tmp_path), "--dry-run"])


def test_session_settings_keep_the_users_permission_rules():
    path = GB.gemini_dir() / "antigravity-cli" / "settings.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"model": "x", "useG1Credits": True, "permissions": {"allow": ["command(git status)"], "deny": ["command(rm)"]}}))
    settings = GB.session_settings(research=False)
    assert settings["useG1Credits"] is False and "model" not in settings
    assert settings["permissions"] == {"allow": ["command(git status)", "mcp(alnair_clp/*)"], "deny": ["command(rm)"]}


def test_session_env_drops_billing_variables_and_code_mode():
    env = GB.session_env({"GEMINI_API_KEY": "k", "GOOGLE_API_KEY": "k", "AGY_ADC_AUTH": "true", "PATH": "/bin",
                          "CLAUDE_CODE_EXPERIMENTAL_CODE_MODE": "1"}, {"ALNAIR_BACKEND": "gemini"})
    assert env == {"PATH": "/bin", "ALNAIR_BACKEND": "gemini"}


def test_missing_agy_says_how_to_install(monkeypatch, tmp_path):
    monkeypatch.setattr(GB.shutil, "which", lambda name: None)
    monkeypatch.setattr(GB.Path, "home", staticmethod(lambda: tmp_path))
    with pytest.raises(RuntimeError, match="antigravity.google/download"):
        GB.agy_binary()
    assert "isn't installed" in GB.sync_catalog()["error"]
    assert "isn't installed" in GB.status(REPO, "/usr/bin/python3")["error"]


FIXTURE = REPO / "claude-clp" / "tests" / "fixtures" / "agy-session.jsonl"


def fake_agy(started, code=0, record=True):
    """Stands in for NATIVE.run_child: what agy does to the run folder (its status line records the transcript)."""
    def run_child(argv, env):
        started.update(argv=argv, env=env)
        if record:
            (Path(env["CLAUDE_CLP_RUN_DIR"]) / "agy-session.json").write_text(json.dumps(
                {"conversation_id": "c0ffee", "transcript_path": str(FIXTURE), "model": "gemini-4-carbon-high"}))
        return code
    return run_child


def test_a_launch_writes_the_agent_runs_agy_as_a_child_and_writes_the_note(monkeypatch, tmp_path, capsys):
    synced()
    started, notes = {}, []
    monkeypatch.setattr(L.NATIVE, "run_session", lambda *a: pytest.fail("Gemini sessions run as a child"))
    monkeypatch.setattr(L.NATIVE, "run_child", fake_agy(started, code=3))
    monkeypatch.setattr(GB, "write_note", lambda *a, **kw: notes.append(kw) or {"ok": True, "path": "/vault/x.md"})
    monkeypatch.setattr(L, "load_gemini", lambda: GB)
    monkeypatch.chdir(tmp_path)
    assert L.main(["--model", "carbon", "--project", str(tmp_path), "hello"]) == 3  # agy's exit code
    env = started["env"]
    assert env["ALNAIR_BACKEND"] == "gemini" and env["CLAUDE_MEM_SESSION_ID"] and env["ALNAIR_GEMINI_CODE_MODE"] == "unavailable"
    meta = json.loads((L.STATE / env["CLAUDE_MEM_SESSION_ID"] / "mem.json").read_text())
    assert meta["backend"] == "gemini" and meta["model"] == "gemini-4-carbon-high" and meta["exitCode"] == 3
    assert meta["transcript"] == str(FIXTURE) and meta["sessionNote"] == {"ok": True, "path": "/vault/x.md"}
    assert meta["preflight"]["buckets"] == {"gemini-weekly": 0.88, "gemini-5h": 0.81}
    assert meta["codeMode"]["active"] is False and meta["routing"] is None  # --model carbon is explicit
    assert notes[0]["run_id"] == env["CLAUDE_MEM_SESSION_ID"] and notes[0]["transcript"] == FIXTURE
    agent = Path(meta["agent"])
    assert agent == GB.agents_dir() / "alnair.md" and GB.MARKER in agent.read_text()
    io = capsys.readouterr()
    assert "code mode n/a in agy" in io.out and "session note /vault/x.md" in io.err


def test_no_transcript_means_no_note_and_says_so(monkeypatch, tmp_path, capsys):
    synced()
    monkeypatch.setattr(L.NATIVE, "run_child", fake_agy({}, record=False))
    monkeypatch.setattr(GB, "write_note", lambda *a, **kw: pytest.fail("no transcript, no note"))
    monkeypatch.setattr(L, "load_gemini", lambda: GB)
    monkeypatch.chdir(tmp_path)
    assert L.main(["--model", "neon", "--no-code-mode", "--project", str(tmp_path), "hi"]) == 0
    io = capsys.readouterr()
    assert "no session note (no agy transcript found" in io.err and "code mode off" in io.out


def test_the_note_writer_makes_a_gemini_note_from_an_agy_transcript(tmp_path):
    vault, store = tmp_path / "vault", tmp_path / "store"
    env = {**os.environ, "CLAUDE_MEM_VAULT": str(vault), "CLP_STORE": str(store), "ALNAIR_BACKEND": "gemini",
           "CLAUDE_MEM_STORE": str(store), "ALNAIR_GEMINI_CODE_MODE": "unavailable", "CLP_NO_REFRESH": "1"}
    out = GB.write_note(L.tool_python(), L.CLP_ROOT / "bin" / "vault_session_note.py", run_id="run-abc12345",
                        transcript=FIXTURE, project=tmp_path, env=env)
    assert out.get("ok") is True, out
    body = Path(out["path"]).read_text()
    assert Path(out["path"]).is_relative_to(vault) and "# Gemini Session" in body and "agy has no Code Mode" in body


def test_preflight_passes_on_a_healthy_plan_and_can_be_skipped(monkeypatch):
    assert GB.preflight() == {"ok": True, "buckets": {"gemini-weekly": 0.88, "gemini-5h": 0.81}}
    monkeypatch.setenv("ALNAIR_GEMINI_PREFLIGHT", "0")
    conftest.AGY_USAGE_TEXT[0] = "Eligibility check failed"
    assert GB.preflight()["skipped"]


@pytest.mark.parametrize("text", [
    "Eligibility check failed: Your current account is not eligible for Antigravity. Sign in at https://example.test\n",
    "Error: not logged in\n",
])
def test_preflight_refuses_a_signed_out_or_ineligible_agy_and_never_signs_in(text):
    conftest.AGY_USAGE_TEXT[0] = text
    with pytest.raises(RuntimeError) as err:
        GB.preflight()
    msg = str(err.value)
    assert "Sign in yourself" in msg and "Google AI Pro or Ultra" in msg and "never signs in" in msg


def test_preflight_refuses_a_used_up_limit_with_its_reset_time():
    conftest.AGY_USAGE_TEXT[0] = conftest.agy_usage(five_hour=0)
    with pytest.raises(RuntimeError, match="five-hour limit is used up; it resets .*AI credits off"):
        GB.preflight()


def test_preflight_lets_an_unreadable_answer_through_with_a_warning():
    conftest.AGY_USAGE_TEXT[0] = "something new\n"
    assert "warning" in GB.preflight()


def test_a_signed_out_agy_stops_the_launch_before_anything_is_written(monkeypatch, tmp_path):
    synced()
    conftest.AGY_USAGE_TEXT[0] = "Eligibility check failed: not eligible\n"
    monkeypatch.setattr(L.NATIVE, "run_child", lambda *a: pytest.fail("agy must not start"))
    with pytest.raises(RuntimeError, match="Sign in yourself"):
        L.main(["--model", "neon", "--project", str(tmp_path), "hi"])
    assert not (GB.agents_dir() / "alnair.md").exists()


def test_an_account_without_neon_or_carbon_gets_sign_in_advice():
    conftest.AGY_MODELS_TEXT[0] = "gemini-4-hydrogen-high\tGemini 4 Hydrogen (High)\n"
    synced()
    with pytest.raises(ValueError, match="offers only hydrogen: it is likely signed in to an account or plan without"):
        GB.resolve_model("carbon")
    assert GB.resolve_model("hydrogen")[0] == "gemini-4-hydrogen-high"


def test_neon_and_carbon_are_launcher_words_even_when_agy_lacks_them(tmp_path, monkeypatch):
    conftest.AGY_MODELS_TEXT[0] = "gemini-4-hydrogen-high\tGemini 4 Hydrogen (High)\n"
    synced()
    monkeypatch.setattr(L, "load_gemini", lambda: GB)
    with pytest.raises(ValueError, match="offers only hydrogen"):
        L.main(["--model", "neon", "--project", str(tmp_path), "hi"])


# ---- routing, Code Mode, status line ----------------------------------------------------------------------

ROUTER = REPO / "lab" / "plugin" / "hooks" / "register.js"


def test_routing_matches_the_labelled_prompts():
    prompts = json.loads((REPO / "claude-mem" / "routing" / "labelled-prompts.json").read_text())
    want = {"easy": "neon", "medium": "neon", "hard": "carbon", "extreme": "carbon"}
    assert prompts and all(GB.route(p["prompt"], ROUTER)["alias"] == want[p["label"]] for p in prompts)
    assert GB.route("place a limit order on IBKR", ROUTER)["tier"] == "financial"
    assert GB.route("", ROUTER) == {"tier": "default", "alias": "neon", "reason": "default route (no prompt)"}


@pytest.mark.parametrize("args,model,routed", [
    (["--model", "gemini", "find the root cause of this race condition"], "gemini-4-carbon-high", "hard"),
    (["--backend", "gemini", "rename a variable"], "gemini-4-neon-high", "default"),
    (["--model", "neon", "find the root cause of this race condition"], "gemini-4-neon-high", None),
    (["--gemini-model", "neon-low", "prove this theorem"], "gemini-4-neon-low", None),
])
def test_an_unpinned_gemini_session_is_routed_by_its_prompt(capsys, tmp_path, args, model, routed):
    synced()
    out = dry(capsys, *args[:-1], "--project", str(tmp_path), args[-1])
    assert out["model"] == model and (out["routing"] or {}).get("tier") == routed


def test_alnair_gemini_model_pins_the_model_over_routing(capsys, tmp_path, monkeypatch):
    synced()
    monkeypatch.setenv("ALNAIR_GEMINI_MODEL", "neon")
    out = dry(capsys, "--model", "gemini", "--project", str(tmp_path), "prove the theorem")
    assert out["model"] == "gemini-4-neon-high" and out["routing"] is None


@pytest.mark.parametrize("args,env,requested,source", [
    ([], None, True, "default"),
    (["--no-code-mode"], None, False, "flag"),
    ([], "0", False, "shell"),
])
def test_code_mode_is_resolved_like_claude_but_never_claimed(capsys, tmp_path, monkeypatch, args, env, requested, source):
    synced()
    if env is not None:
        monkeypatch.setenv("ALNAIR_CODE_MODE", env)
    monkeypatch.setattr(L, "shell_environ", lambda: dict(os.environ))
    out = dry(capsys, "--model", "neon", *args, "--project", str(tmp_path))
    assert out["codeMode"]["requested"] is requested and out["codeMode"]["active"] is False
    assert out["codeMode"]["source"] == source


def load_statusline():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gemini_statusline", REPO / "claude-mem" / "bin" / "gemini_statusline.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


STATUS = {"conversation_id": "c0ffee", "transcript_path": "/x/transcript.jsonl",
          "model": {"id": "gemini-4-carbon-high", "display_name": "Gemini 4 Carbon (High)", "effort": None},
          "context_window": {"used_percentage": 14.2},
          "quota": {"gemini-weekly": {"remaining_fraction": 0.88}, "gemini-5h": {"remaining_fraction": 0.1, "reset_in_seconds": 3720}},
          "cycle_mode": "plan"}


def test_statusline_shows_model_context_quota_and_code_mode():
    lines = load_statusline().render(STATUS, {"ALNAIR_GEMINI_CODE_MODE": "unavailable", "CLAUDE_MEM_SESSION_ID": "abcdef123456"})
    assert lines[0] == ("Alnair · Gemini · Gemini 4 Carbon (High) · ctx 14% · 5h 10% left · week 88% left · plan · "
                        "code mode n/a (agy has none) · run abcdef12")
    assert lines[1].startswith("⚠ Gemini 5h limit nearly used (10% left, resets in 1h02m)")


def test_statusline_records_the_transcript_and_survives_bad_input(tmp_path, monkeypatch, capsys):
    sl = load_statusline()
    sl.record(tmp_path, STATUS)
    assert json.loads((tmp_path / "agy-session.json").read_text())["transcript_path"] == "/x/transcript.jsonl"
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert sl.main(["--run", str(tmp_path)]) == 0
    assert "Alnair status unavailable" in capsys.readouterr().out


def test_the_transcript_is_found_from_the_record_or_the_new_conversation(tmp_path):
    import time
    run = tmp_path / "run"
    run.mkdir()
    started = time.time()
    conv = GB.brain_dir() / "c0ffee" / ".system_generated" / "logs"
    conv.mkdir(parents=True)
    (conv / "transcript.jsonl").write_text('{"step_index":0,"type":"USER_INPUT","content":"<USER_REQUEST>hi</USER_REQUEST>"}\n')
    assert GB.find_transcript(run, started, "hi") == conv / "transcript.jsonl"  # no record: the one new conversation
    assert GB.find_transcript(run, started + 3600) is None  # nothing newer than the launch
    # agy 1.5.25 reports a transcript_path under ~/.gemini/antigravity/ that doesn't exist; the id still finds it
    (run / "agy-session.json").write_text(json.dumps({"conversation_id": "c0ffee", "transcript_path": "/nope/transcript.jsonl"}))
    assert GB.find_transcript(run, started + 3600) == conv / "transcript.jsonl"


def test_run_child_returns_the_exit_code_and_restores_ctrl_c(monkeypatch):
    import signal
    import subprocess
    import sys
    before = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(subprocess, "call", lambda argv, env: 7 if signal.getsignal(signal.SIGINT) is signal.SIG_IGN else 0)
    assert L.NATIVE.run_child([sys.executable, "-c", "pass"], {}) == 7
    assert signal.getsignal(signal.SIGINT) is before


def test_windows_statusline_command_is_quoted_for_cmd(monkeypatch):
    monkeypatch.setattr(L.NATIVE, "WINDOWS", True)
    cmd = L.NATIVE.command_line([r"C:\Users\me\alnair\.venv\Scripts\python.exe",
                                 r"C:\Users\me\alnair\claude-mem\bin\gemini_statusline.py", "--run", r"C:\Users\me\.clp\run 1"])
    assert cmd == ('C:/Users/me/alnair/.venv/Scripts/python.exe C:/Users/me/alnair/claude-mem/bin/gemini_statusline.py '
                   '--run "C:/Users/me/.clp/run 1"')


# ---- the agent file ---------------------------------------------------------------------------------------

def test_agent_file_carries_both_servers_and_the_guide():
    text = GB.agent_text(REPO, "/usr/bin/python3", research=True)
    head = text.split("---")[1]
    assert "name: alnair\n" in head and "mainAgent: true" in head and "subagent: false" in head
    assert "name: alnair_clp" in head and "name: alnair_research" in head
    assert json.dumps(str(REPO / "claude-clp/bin/clp_mcp.py")) in head
    assert "session_lookup" in text and "alnair --model opus" in text
    lean = GB.agent_text(REPO, "/usr/bin/python3", research=False)
    assert "alnair_research" not in lean and "name: alnair-no-research" in lean


def test_setup_is_idempotent_and_remove_takes_only_alnairs_files():
    first = GB.setup(REPO, "/usr/bin/python3")
    assert [a["changed"] for a in first["agents"]] == [True, True]
    assert [a["changed"] for a in GB.setup(REPO, "/usr/bin/python3")["agents"]] == [False, False]
    other = GB.agents_dir() / "mine.md"
    other.write_text("---\nname: mine\n---\n")
    assert len(GB.remove()["removed"]) == 2 and other.exists() and not GB.agent_path(True).exists()


def test_a_users_own_alnair_agent_is_never_overwritten():
    path = GB.agent_path(True)
    path.parent.mkdir(parents=True)
    path.write_text("---\nname: alnair\n---\nmy own\n")
    with pytest.raises(ValueError, match="wasn't written by Alnair"):
        GB.ensure_agent(REPO, "/usr/bin/python3")
    assert GB.remove()["keptNotAlnairs"] == [str(path)] and path.read_text().endswith("my own\n")


def test_gemini_setup_command(capsys):
    assert L.main(["gemini-setup", "--dry-run"]) == 0
    assert all(a["dryRun"] for a in json.loads(capsys.readouterr().out)["agents"])
    assert not GB.agent_path(True).exists()


def test_status_never_starts_a_session():
    synced()
    report = GB.status(REPO, "/usr/bin/python3")
    assert report["version"] == "1.5.25" and "gemini-4-carbon-high" in report["models"]
    assert report["agents"]["alnair"].startswith("missing")


def test_guides_say_how_to_reach_gemini():
    assert "alnair --model gemini" in L.MEM_GUIDE
    assert "alnair --model gemini" in L.load_codex().guide("gpt-6.2-astra")
