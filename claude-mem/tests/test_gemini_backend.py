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
    assert json.loads(flag(argv, "--settings")) == {"useG1Credits": False, "modelProvider": "", "permissions": {
        "allow": ["mcp(alnair_clp/*)", "mcp(alnair_research/*)"]}}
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


def test_a_launch_writes_the_agent_and_records_the_run(monkeypatch, tmp_path):
    synced()
    started = {}
    monkeypatch.setattr(L.NATIVE, "run_session", lambda argv, env: started.update(argv=argv, env=env) or 0)
    monkeypatch.chdir(tmp_path)
    assert L.main(["--model", "carbon", "--project", str(tmp_path), "hello"]) == 0
    env = started["env"]
    assert env["ALNAIR_BACKEND"] == "gemini" and env["CLAUDE_MEM_SESSION_ID"]
    meta = json.loads((L.STATE / env["CLAUDE_MEM_SESSION_ID"] / "mem.json").read_text())
    assert meta["backend"] == "gemini" and meta["model"] == "gemini-4-carbon-high"
    agent = Path(meta["agent"])
    assert agent == GB.agents_dir() / "alnair.md" and GB.MARKER in agent.read_text()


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
