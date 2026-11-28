# Lean Codex Engine

**Less unnecessary context. Smaller patches. Verified results.**

A lightweight skill for Codex that keeps coding work focused: agree on scope, read only what matters, make the smallest correct change, and verify before finishing. Its Python tools run locally with no third-party packages.

> Measured: **96.58–97.28% smaller diagnostic output** on two synthetic CI logs, preserving every injected failure line. This is **not** a measured reduction in total ChatGPT/Codex tokens, credits, or subscription usage.

## What it does

- **Fast path:** simple changes across 1–2 files and fewer than about 30 changed lines run inline, without subagents.
- **Contract first:** four lines define the goal, target files, non-goals, and verification command.
- **Bounded discovery:** explorer responses stay within 15 lines; reviewer responses stay within 10.
- **Minimal patches:** exact file allowlists, debug-output detection, diff limits, and targeted tests.
- **Two-strike stop:** two identical verification failures trigger a four-line blocker report instead of more retries.
- **Explicit cleanup:** close owned agents when supported; otherwise verify none remain active and identify retained completed threads.

## Live test results

Measurements collected locally on Windows with Python 3.12, 28 November 2026.

| Log fixture | Raw UTF-8 bytes | Filtered JSON bytes | Output reduction | Exact failures preserved |
|---|---:|---:|---:|---:|
| 400 lines: 392 passing + 8 failure lines | 16,622 | 569 | **96.58%** | **8/8** |
| 600 lines: 590 passing + 10 failure lines | 25,005 | 681 | **97.28%** | **10/10** |

The baseline is the complete log text; the comparison is the extractor's complete JSON stdout, including metadata and its newline. Reduction is `100 × (1 − filtered_bytes / raw_bytes)`. These are deterministic output measurements, not two model sessions.

Other executed checks:

| Check | Observed result |
|---|---|
| Tiny addition fix | Targeted assertion and diff gate passed; zero subagents |
| Context audit | One-line JSON summary |
| Cross-module repair | Three one-line fixes; tests and diff gate passed |
| Agent return limits | Explorer: 3 lines; reviewer: 1 line (`PASS`) |
| Repeated impossible assertion | Stopped after exactly two identical failures |
| Cleanup | Temporary test directory removed; zero running test agents |
| Lifecycle limitation | Three completed threads retained because `close_agent` was unavailable |
| Regression harness | 22/22 test groups passed in the last completed validation |

### How much does it save versus standard ChatGPT or Codex?

**Total token and credit savings have not been measured.** Smaller tool output can reduce context sent to a model, but instruction overhead, caching, reasoning, model choice, retries, and subagents affect total usage. The runtime did not expose usable per-run usage totals; no percentage claim is made for subscription quota or credits.

For a fair model-level comparison, prepare one fixed repository and duplicate it into separate fresh sessions. Keep model, reasoning, tools, permissions, and acceptance tests identical; enable the skill only in the treatment session. Count all input, cached-input, output, and subagent usage where available. Record successful tests and elapsed time, alternate run order, and repeat before claiming a general saving. A fresh session alone does not establish an identical cache state.

## Quick start

Requires **Python 3.11+** and **Git**. The scripts have no external Python dependencies.

Place this folder at `~/.agents/skills/lean-codex-engine/` for a Codex client that supports that skill location. Invoke:

```text
$lean-codex-engine Fix <reproduction> in <exact files>; verify with <command>.
```

Without installation, ask your agent to read the local `SKILL.md` and follow it. Copying a folder locally does not install it into ChatGPT's hosted skill directory.

### Optional Codex agent profiles

From this repository:

```text
python scripts/install_agents.py
```

The installer is entirely offline. It uses `CODEX_HOME/agents` when `CODEX_HOME` is set, otherwise `~/.codex/agents`. Identical profiles remain unchanged; replaced files receive lossless `.bak` backups, numbered to avoid overwriting previous backups. Permission failures return exit code 1 and identify the blocked path without a traceback.

For a project-specific destination:

```text
python scripts/install_agents.py --dest .codex/agents
```

Merge [the config snippet](references/agents-config.toml) into your existing Codex config without duplicating its `[agents]` table. See [subagent setup](references/subagents.md). Profiles include `sandbox_mode` intent, but current Codex inherits parent permissions; those fields do not establish independent sandbox boundaries. Models are deliberately unspecified for portability.

## Six additional stress tests and downloadable game

Read the [full executed test output](docs/TEST_RESULTS.md), including the core 22-group harness and these six additional test scenarios:

1. Extract 10 exact failures from more than 100,000 passing log lines.
2. Preserve a late root error on a physical log line exceeding 64 KiB.
3. Audit Unicode/space paths and CRLF files; reinstall profiles idempotently.
4. Reject an out-of-scope staged edit even when the working-tree edit cancels it.
5. Bound diagnostics from a failing command emitting over 2.5 MB of output.
6. Exercise **Signal Run**, an offline 3D arena game, including 10,000 simulation updates with 384 blocks, 128 signals, and 96 drones.

**[Download Signal Run ZIP](downloads/lean-3d-game.zip?raw=1)** · [Game source and controls](benchmarks/game/README.md) · [Download the complete repository](https://github.com/loganck2313-stack/lean-codex-engine/archive/refs/heads/main.zip)

Extract the game ZIP, open `index.html`, select **Start run**, then use WASD, arrow keys, or the touch pad. Collect eight gold signals and avoid red drones. The renderer projects 3D geometry onto Canvas 2D; no CDN, assets, engine installation, or network connection is required.

The game is a bounded workload, not a measured 10% credit test. Its automated simulation checks passed; browser rendering could not be verified in this runtime because local preview access was unavailable. See the test report for timing and limitations.

```text
python -B scripts/validate_extra.py
node benchmarks/game/test_game.cjs
```

## Claude compatibility

**Claude compatibility is untested, not certified.** The workflow is plain Markdown and the utilities are ordinary local Python scripts, so they are candidates for use with Claude environments that support local files and command execution. Adapt invocation, delegation, and cleanup to the tools exposed by that environment. The Codex TOML agent profiles and `$lean-codex-engine` invocation are Codex-specific; do not assume they configure Claude. No Claude end-to-end run has been performed.

## Included tools

| Script | Purpose |
|---|---|
| `scripts/context_budget.py` | Audit selected files and worktree metadata without mutation; emit compact JSON |
| `scripts/extract_errors.py` | Retain likely root errors and bounded stack frames; disclose truncation |
| `scripts/diff_gate.py` | Check exact changed-file scope, debug additions, diff size, and targeted verification |
| `scripts/install_agents.py` | Install the three role profiles offline with backups |
| `scripts/validate_skill.py` | Exercise isolated regression fixtures and remove them afterward |

Run validation from this folder:

```text
python -B scripts/validate_skill.py
```

See [command examples](references/contracts.md) for script arguments. The gate requires a committed Git baseline. It checks staged, unstaged, and untracked changes; it cannot distinguish pre-existing user edits from task edits on the same allowed file. Preserve user work and isolate overlapping changes.

## Limits and design choices

Error extraction and debug detection are heuristics. An empty error summary never proves a successful build; retain exit codes and the original log. Binary detection, hashing, and backups intentionally preserve bytes; text I/O uses UTF-8 with replacement handling.

Passing every harness fixture demonstrates those checks, not universal correctness or guaranteed savings. Human or model review is still needed for semantic correctness and scope. No automatic database maintenance, global log pruning, forced worktree removal, or dependency installation is performed.

This is an original implementation inspired by bounded-context and minimal-diff workflows. See [source notes](references/sources.md). WarpGrep and external skill collections are optional inspiration, not bundled dependencies. No affiliation with OpenAI, Anthropic, or Morph is implied.
