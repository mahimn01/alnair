# Choosing a model

Run `alnair --list-models` to see the local Claude IDs, the configured Codex default, supported Codex effort levels and Gemini family names. Add `--dry-run` to a launch to check the route without sending a prompt.

| Command | Default choice | Best fit |
|---|---|---|
| `alnair` | Claude auto-routing | Let the first prompt select the lead |
| `alnair --model sonnet` | Sonnet 5.6 | Routine edits, tests, summaries and repeated work |
| `alnair --model opus` | Opus 5.6 | Debugging across files, architecture, proofs and extended work |
| `alnair --model astra` | GPT-6.3 Astra in Codex | Scientific coding, migrations and tasks with repeated testing |
| `alnair --model gpt` | GPT-6.3 Astra unless configured otherwise | Start Codex with your preferred GPT model |
| `alnair --model fable` | Fable 5.2 when enabled | Request Fable explicitly |
| `alnair --model gemini` | Neon or Carbon in Antigravity | Use the [Gemini runner](gemini.md) |

## Inside a session

In Claude Code, type `/lab-model` to see the current lead and choices. Use `/lab-model opus` for the next task, or `/lab-model opus now` to switch immediately and rebuild the prompt cache. Start an independent task with `/lab-new`. A resumed conversation keeps its existing model, including a previous release.

Claude Code, Codex and Antigravity run as separate programs. In Claude, `/lab-model astra`, `/lab-model gpt` and `/lab-model gemini` explain how to change programs without changing the Claude route. In [Codex](codex.md), `/model` selects a GPT model.

## Claude routing

With `auto`, the first prompt selects the lead for that task. Alnair checks the following rules in order.

| Prompt | Model | Effort |
|---|---|---|
| Long projects, open research problems, formal verification or many repositories | Opus 5.6 | xhigh |
| Architecture, security, proofs, root causes, race conditions or ambiguous tasks | Opus 5.6 | xhigh |
| Brokerage or options trading | Sonnet 5.6 | high |
| Everything else | Sonnet 5.6 | medium |

Financial work always requires an Opus review. Reviewers and hard reasoning workers get Opus. Other workers start on Sonnet. Explicit Haiku or Sonnet requests for ordinary workers are preserved.

For Fable, start a separate session with `alnair --model fable` so the advisor and reasoning settings match. `alnair fable-check` checks local transcripts for an interactive Fable reply in the last seven days. The `--enable` and `--disable` flags override this check without making a model call.

## Why these defaults

[Anthropic's December 2026 comparison](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6) reports 73.0% for Opus, 67.9% for Sonnet and 67.3% for Astra on Terminal-Bench 4.1. Sonnet's input and output rates are half those of Opus. [Artificial Analysis](https://artificialanalysis.ai/articles/claude-opus-5-6-and-sonnet-5-6) found that Opus at xhigh matched Fable at max on its Intelligence Index at about one tenth the cost per task, while Astra led on Terminal-Bench-Science. [OpenAI reports](https://openai.com/index/introducing-gpt-6-3-astra/) strong code migration results and supports optional persistent work in Codex.

These are published results with different runners and effort settings. They do not measure performance or subscription usage in Alnair. The local routing tests check which model Alnair chooses.

## Exact versions and discovery

Use [Claude Code 2.1.354 or later](https://code.claude.com/docs/en/model-config) for 5.6. `sonnet` and `opus` follow the installed CLI's aliases, which can depend on account access and fast mode. A fallback to 5.5 stays with that task and leaves 5.6 in the picker. For a particular release, pass a listed ID such as `--model claude-opus-5-6` or `/lab-model claude-sonnet-5-6 now`. An exact ID still goes through Alnair's routing and availability checks. Passing a model flag after `--` is blocked.

Alnair merges the shipped `lab/plugin/hooks/model-catalog.js` with `~/.clp/model-catalog.json` (or `CLAUDE_LAB_MODEL_CATALOG`). Claude Code's public help supplies aliases. Sessions report the actual IDs served. A new catalog revision or CLI binary triggers a refresh, otherwise Alnair checks daily. `alnair update` forces a check. A listed ID does not guarantee account access.
