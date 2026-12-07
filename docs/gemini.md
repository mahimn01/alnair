# Gemini through the Antigravity CLI: design note

Alnair runs Gemini models the way it runs GPT: as a separate program on the user's own subscription, with the same
memory and research tools and the same session ledger. The program is Google's Antigravity CLI (`agy`), signed in
with a Google account. The code is `claude-mem/bin/gemini_backend.py`, next to the Codex backend it mirrors.

## How the pieces map

| Concern | Claude (Claude Code) | GPT (Codex) | Gemini (agy) |
| --- | --- | --- | --- |
| Start | `alnair` | `alnair --model gpt` | `alnair --model gemini`, `--model carbon`, `--model neon`, `--gemini-model ID` |
| Model list | `claude --help` aliases, learned into `~/.clp/model-catalog.json` | Codex's `models_cache.json` | `agy models`, learned into `~/.clp/gemini-model-catalog.json` |
| Memory + research tools | plugins passed per run | `-c mcp_servers.*` overrides per run | Alnair's custom agent `alnair` (`~/.gemini/config/agents/alnair.md`), chosen with `--agent alnair` |
| Alnair's instructions | appended system prompt | `developer_instructions` override | the agent file's body (its system prompt) |
| Session id for the ledger | settings env | env, passed to the servers by name | env: agy's MCP servers inherit the session's environment |
| Billing guard | no API key, no headless | strips `OPENAI_API_KEY`, forces ChatGPT login | strips `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `AGY_ADC_AUTH`; `--settings` turns AI credits off and keeps the subscription provider |
| Headless | refused | refused | `--print` allowed (one turn); the Google subscription permits it and credits stay off |
| Resume | lab run id or `latest` | `codex resume` | `agy --continue` or `--conversation ID` |
| Code Mode | on by default | none | none |
| Session notes | Stop/PreCompact/SessionEnd hooks | Codex hooks | not yet (see gaps) |

## Model discovery

`agy models` prints `<id><TAB><name>` lines for what the signed-in account can use. It starts no conversation and
spends no quota. Alnair runs it at most once a day (or when the `agy` binary changes, or on `alnair update`) and
keeps the result in `~/.clp/gemini-model-catalog.json` (`ALNAIR_GEMINI_CATALOG` moves it). A model that appears there
is usable at once, with no code change:

- any listed id works with `--gemini-model`, including non-Gemini ids agy serves;
- ids of the form `gemini-<version>-<family>-<level>` also give a family alias. `carbon` resolves to the newest
  version's `high` level (falling back to xhigh, medium, low), `carbon-low` to that level. The aliases in the cached
  catalog are also `--model` choices, read from the cache only so parsing the command line never starts agy;
- an id the list doesn't have triggers one forced re-check before Alnair refuses it.

A failed check (agy missing, signed out, offline) keeps the catalog that is there. Without any catalog, a full id
passes unchecked and an alias is refused with a pointer to `alnair update`.

## The agent file

agy can't take MCP servers per session on the command line, and its global `mcp_config.json` would put Alnair's
servers into every plain `agy` session (including scripted reviews). A custom agent scopes them: the agent's
frontmatter lists the two servers and its body is Alnair's guide, and only a session started with `--agent alnair`
loads it. Alnair writes `alnair.md` (and `alnair-no-research.md` for `--no-research`) at each Gemini launch when it
is missing or out of date, marks it as its own, refuses to overwrite a file of that name it didn't write, and
`alnair gemini-setup --remove` deletes only its own files. The files hold local paths (the checkout and its Python),
so they live only under `~/.gemini`, never in the repo.

The session's per-run values (CLP session id, store, vault, research home) reach the servers through the
environment, which agy's stdio MCP servers inherit. agy does not interpolate `${VAR}` in an agent's `env` block, so
the file has no env block.

Permissions: each session's `--settings` adds `mcp(alnair_clp/*)` and `mcp(alnair_research/*)` to the allow rules, so
the memory and research tools run without a prompt, as they do in Claude sessions. The user's own rules from
`~/.gemini/antigravity-cli/settings.json` are copied in first, so they hold whether agy merges or replaces that key.

## Mixing models

Inside a Gemini session, agy's `/model` switches among the models agy lists. Across backends, as with GPT, you exit
and start the other one: `alnair` for Claude, `alnair --model gpt` for Codex, `alnair --model carbon` for Gemini. All
of them write to `~/.clp/sessions`, so `session_lookup` with `latest` or a listed id picks up what another backend
saved. Inside Claude, `/lab-model gemini` (or `carbon`, `neon`) explains the switch. Auto-routing never picks Gemini,
for the same reason it never picks GPT: there's no measured basis yet.

## Gaps against the Claude backend

- **Session notes.** agy has Stop and SessionEnd-style hooks only in global, workspace or plugin `hooks.json`, not per
  agent or per session, and its transcript format isn't documented as stable. Writing a global hook would touch
  every agy session, so notes are left out for now.
- **Routing, the lab status line, subagent rules, Remote Control and Code Mode** are Claude Code features.
- **Quota.** Gemini models share a five-hour and a weekly limit on the Google plan. When they run out agy says so and
  stops; Alnair never turns credits on or retries.
- **Permissions inside a session** follow agy's own mode (`--mode accept-edits|auto|plan` after `--`) and
  `toolPermission` setting; Alnair doesn't map Claude's `--permission-mode` onto them.
- **Windows** uses the same code path (`agy.exe` on PATH or in `~/.local/bin`, a child process as for Claude); it
  has unit tests but hasn't been run against a real agy on Windows.

## What was checked against a real agy (1.5.25, macOS)

- `agy models` parsing and the catalog: 20 ids, aliases `carbon`, `neon`, `hydrogen` resolved to the `-high` ids.
- `alnair --model neon --print` and `alnair --model carbon --print --output-format stream-json`: agy started with
  `--agent alnair` read from `~/.gemini/config/agents/`, served the requested model (its log and the stream's `init`
  event name it), and each model called `alnair_clp/session_list` without a permission prompt. The Carbon session
  listed the ledger entry the Neon session had just created, so the two share memory.
- An agent's MCP servers inherit the session's environment; `${VAR}` in an agent's `env` block is passed literally.
- The interactive TUI launch (`--prompt-interactive`) was checked only as a command line (dry run and unit tests),
  not driven in a terminal.
