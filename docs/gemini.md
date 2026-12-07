# Gemini models through the Antigravity CLI

Install the Antigravity CLI from https://antigravity.google/download and run `agy` once to sign in with the Google account that has your Google AI plan. Then:

```sh
alnair --model gemini "..."                         # routed: Neon High, or Carbon High for hard work
alnair --model carbon "..."                         # the newest Carbon, High level (gemini-4-carbon-high)
alnair --gemini-model neon-xhigh "..."              # a family with a level, or any id `agy models` lists
alnair --model carbon --effort high "..."           # low, medium, high, xhigh or max
alnair --model carbon --print "review this diff"    # one headless turn; --output-format text|json|stream-json
alnair --model gemini --resume                      # agy --continue; --resume ID for agy --conversation ID
alnair --model gemini -- --mode accept-edits        # anything after -- goes to agy
alnair gemini-setup                                 # write Alnair's agy agent files now (launches do it anyway)
alnair gemini-setup --remove                        # delete them (only the files Alnair wrote)
```

The session is the normal `agy` terminal UI on your Google plan. Alnair starts it with `--agent alnair`, a custom agent it writes to `~/.gemini/config/agents/alnair.md`: the CLP memory and research MCP servers, plus Alnair's guide as the agent's instructions. Plain `agy` sessions don't load it. For each session Alnair also passes `--settings` (agy never saves these) that turn AI credits off, keep the subscription as the model provider, and allow Alnair's own MCP tools next to your permission rules. It removes `GEMINI_API_KEY`, `GOOGLE_API_KEY` and `AGY_ADC_AUTH` from the session's environment, so a session can't move to API or Cloud billing. When the plan's five-hour or weekly Gemini limit runs out, agy says so and stops; Alnair never buys credits or retries.

New Gemini models show up on their own. Alnair reads `agy models` once a day (or when agy changes, or on `alnair update`) into `~/.clp/gemini-model-catalog.json`. Any listed id works with `--gemini-model`, and ids shaped `gemini-<version>-<family>-<level>` also give a family alias (`carbon`, `neon`, `hydrogen`, ...) that becomes a `--model` choice. Set `ALNAIR_GEMINI_MODEL` in `config.env` to change the default.

Inside agy, `/model` switches among the models agy lists. To use Claude or GPT you exit and run `alnair` or `alnair --model gpt`; inside Claude, `/lab-model gemini` says the same. All three share `~/.clp/sessions`, so `session_lookup` with `latest` picks up what another backend saved.

Gemini sessions get session notes too: Alnair runs agy as a child and writes the vault note from agy's transcript when it exits. Unless you pin a model, `alnair --model gemini "..."` routes the first prompt with the Claude router's word lists: plain work goes to Neon, hard, financial or long-horizon work to Carbon. agy shows Alnair's status line (model, context, five-hour and weekly limits left, Code Mode). Before each session Alnair runs `agy usage --json` and stops with a clear message if agy is signed out, the account isn't eligible, or a limit is used up (`ALNAIR_GEMINI_PREFLIGHT=0` skips it); it never signs in for you. agy has no Code Mode, so a Gemini session runs without it and says `code mode n/a` instead of claiming it. What doesn't carry over: per-prompt routing, subagent rules and `--remote-control`. The design notes below explain how, and the gaps.

## Design notes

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
| Code Mode | on by default | none | none: the request is resolved the same way and recorded as unavailable |
| Session notes | Stop/PreCompact/SessionEnd hooks | Codex hooks | written by the launcher after agy exits, from agy's transcript |
| Routing | per prompt, in the lab plugin | none | once, at launch, from the first prompt (Neon or Carbon) |
| Status line | lab status line | Codex's own | `claude-mem/bin/gemini_statusline.py` through agy's `statusLine` setting |
| Sign-in / quota check | none | none | `agy usage --json` before the session |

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

## Session notes

agy's hooks live only in global, workspace or plugin `hooks.json`, so a hook would fire in every agy session. Instead
the launcher runs agy as a child process (on every OS, with Ctrl+C left to agy) and, when agy exits, writes the vault
note with the same `vault_session_note.py` Claude's SessionEnd hook uses. The note's session id is the Alnair run id,
it is tagged `gemini-session` with source `alnair-gemini`, and its prompts, findings, model and changed files come
from agy's `transcript.jsonl` (`USER_INPUT` steps, the text inside `<USER_REQUEST>`, `PLANNER_RESPONSE` text and
edit-tool calls). The transcript is found from what the status line recorded (`agy-session.json` in the run folder),
or else the one conversation agy created after the launch. agy 1.5.25 reports a `transcript_path` under
`~/.gemini/antigravity/` that doesn't exist; the conversation id under `~/.gemini/antigravity-cli/brain/` does, so
that is tried next. The format isn't a documented interface, so unknown lines are skipped. A note is written once,
at the end: there is no mid-session Stop or PreCompact update, and a session killed with its terminal gets none.

## Code Mode

`alnair` resolves Code Mode for a Gemini session by the same rule as for Claude (`--code-mode`/`--no-code-mode`, then
`ALNAIR_CODE_MODE`, default on). agy has no Code Mode, so the session always runs without it, and the result is
recorded honestly instead of claimed: `codeMode` in `mem.json` and `--dry-run` output is `{requested, source,
active: false, reason}`, the banner and status line say `code mode n/a` when it was requested and `code mode off`
with `--no-code-mode`, and the note's Code Mode line says the same. A typed `--code-mode` also prints one line.

## Routing

When the model isn't pinned (`--model gemini` or `--backend gemini`, no `--gemini-model`, no `ALNAIR_GEMINI_MODEL`,
not a resume), the first prompt picks the family with the Claude router's own word lists (`EXTREME`, `FINANCIAL`,
`HARD`, read from `lab/plugin/hooks/register.js` at launch): plain work gets Neon, hard, financial or long-horizon
work gets Carbon. On `claude-mem/routing/labelled-prompts.json` that sends all 24 easy and medium prompts to Neon and
all 24 hard and extreme ones to Carbon. The choice and reason are in the banner, `mem.json` and `--dry-run`. agy
can't change model between turns from outside, so later prompts don't re-route (use `/model` in agy).

## Status line

Each session's `--settings` sets agy's `statusLine` to `gemini_statusline.py --run <run folder>`. It shows the model,
context use, the Gemini five-hour and weekly limits left, agy's mode, Code Mode and the run id, with a warning line
when context passes 85% or a limit drops to 15%. It also records the conversation id for the session note. It never
fails the session.

## Sign-in and quota check

Before a session (not a dry run) Alnair runs `agy usage --json`, which starts no conversation. If agy says it is
signed out or the account isn't eligible, Alnair stops with a message to sign in yourself by running `agy` with the
Google AI Pro or Ultra account; it never signs in, upgrades or buys credits. If the five-hour or weekly Gemini limit
is at 0, it stops and says when it resets. A check that can't run (timeout, unknown output) warns and starts the
session anyway. `ALNAIR_GEMINI_PREFLIGHT=0` skips it. An agy signed in to an account whose model list lacks Neon or
Carbon (the Mac Studio's, on Dec 7 2026, lists only Hydrogen) gets the same sign-in advice when one of those is asked for.

## Gaps against the Claude backend

- **Subagent rules, Remote Control, per-prompt routing and Code Mode** are Claude Code features.
- **Quota.** Gemini models share a five-hour and a weekly limit on the Google plan. When they run out agy says so and
  stops; Alnair never turns credits on or retries.
- **Permissions inside a session** follow agy's own mode (`--mode accept-edits|auto|plan` after `--`) and
  `toolPermission` setting; Alnair doesn't map Claude's `--permission-mode` onto them.
- **Windows** uses the same code path (`agy.exe` on PATH or in `~/.local/bin`, a child process, the status line run
  by `cmd /c` with forward-slash paths); it has unit tests but hasn't been run against a real agy on Windows.

## What was checked against a real agy (1.5.25, macOS)

- `agy models` parsing and the catalog: 20 ids, aliases `carbon`, `neon`, `hydrogen` resolved to the `-high` ids.
- `alnair --model neon --print` and `alnair --model carbon --print --output-format stream-json`: agy started with
  `--agent alnair` read from `~/.gemini/config/agents/`, served the requested model (its log and the stream's `init`
  event name it), and each model called `alnair_clp/session_list` without a permission prompt. The Carbon session
  listed the ledger entry the Neon session had just created, so the two share memory.
- An agent's MCP servers inherit the session's environment; `${VAR}` in an agent's `env` block is passed literally.
- Dec 7 2026, MacBook (Google AI Ultra): `alnair --model gemini --print "Find the root cause ..."` was routed to
  Carbon (`hard or uncertain task`), answered, and left a Gemini note in a scratch vault. An interactive
  `alnair --model neon "Reply exactly HI-OK ..."` driven in a pseudo-terminal showed agy's TUI with Alnair's status
  line (`Alnair · Gemini · Gemini 4 Neon (High) · ctx 3% · 5h 76% left · week 86% left · auto · code mode n/a ...`),
  answered `HI-OK`, exited on Ctrl+C with code 0, and the launcher then wrote the note from the transcript.
- On a machine whose agy lists only Hydrogen, `alnair --model neon` stops with the sign-in advice before writing
  anything.
