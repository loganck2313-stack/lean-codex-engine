# Subagent setup

Run `python <skill>/scripts/install_agents.py` to install the three roles into `~/.codex/agents/`, or use `--dest <project>/.codex/agents`.
The installer preserves replaced files as `.bak` (numbered if needed) and leaves identical profiles untouched.
Merge `references/agents-config.toml` into project or personal `.codex/config.toml`; add keys to an existing `[agents]` table instead of duplicating it.
Inspect and back up existing files before replacement. Do not overwrite user settings blindly.
Models are omitted for portability. Set `model` to an available inexpensive capable model after checking client availability.
Reasoning effort and verbosity are explicit; adapt them if the chosen model does not support a value.
These templates use the standalone schema documented on 2026-11-27. Check older clients' local help for compatibility.
All roles include the requested `sandbox_mode` intent, but current Codex inherits parent permissions; that key cannot establish a separate sandbox.
Explorer/reviewer instructions prohibit edits. For enforcement, use a separate parent session with read-only permissions.
Use the client's exposed spawn/wait/close tools; never invent `close_agent` when unavailable.
In Work mode, use fresh task-only threads where supported (`fork_turns="none"`) and explicit available model settings.
Do not assume local TOML profiles configure Work mode; use its tools directly or execute inline.

## Invocation

After copying the skill folder to `~/.agents/skills/lean-codex-engine/`, invoke:

```text
$lean-codex-engine Fix <reproduction> in <exact files>; verify with <command>.
```

For this uninstalled local copy: `Read <absolute-path>/SKILL.md and follow it for this task.`
Local creation alone does not install a skill in ChatGPT's skill directory.
