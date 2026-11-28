# Contracts and commands

Goal: Correct the reproduced defect; stop after checks, review, and resource accounting.
Target Files: src/example.py; tests/test_example.py (exact paths, no wildcards).
Non-Goals: Features, refactors, dependencies, unrelated existing changes.
Verification Command: ["python", "-m", "unittest", "tests.test_example"]

Pass only this packet, relevant spans, baseline SHA/status, and resource ownership to a worker.
Explorer: <= 15 lines of file:line-range plus a one-line note each; zero raw code blocks.
Reviewer: <= 10 lines of PASS or numbered [CRITICAL] file:line items only.

## CLI

Use absolute script paths and explicit repository roots. Allowlist paths are relative to that root.

```text
python <skill>/scripts/context_budget.py --root <repo> AGENTS.md src/example.py
python <skill>/scripts/extract_errors.py <build.log> --max-lines 60 --max-chars 12000
python <skill>/scripts/diff_gate.py --root <repo> --allow src/example.py --allow tests/test_example.py --verify-json '["python","-m","unittest","tests.test_example"]'
python <skill>/scripts/validate_skill.py
```

Use native shell quoting for JSON; never evaluate untrusted shell strings.
The gate compares index/worktree with HEAD and includes untracked files; it cannot attribute edits to a task.
Require a committed baseline. With existing unrelated edits, isolate the task in an owned worktree or agree a baseline first.
Never revert user edits to pass. An unborn repository blocks the gate until a baseline is established.
Allowlisted files may still contain unrelated edits; semantic review must check every hunk.
For intentional output, approve an exact `--allow-debug path:line`. Binary edits require reviewed `--allow-binary path`.
Verification must be deterministic and noninteractive. Commands run without a shell and with a timeout.
Ignored generated products are outside Git's task diff; inspect them separately when required.

## Measurement

Retain full local logs for bounded rereads; do not silently discard failure evidence.
Compression = 1 - output UTF-8 bytes / input UTF-8 bytes on noisy fixtures, not universal token reduction.
Small or all-error inputs need not compress; preserve evidence and disclose clipping.
Scripts do not call an LLM. Tool invocation, output, parent context, and subagents still consume tokens.
Compare total usage, retries, correctness, and wall time before claiming workflow savings.
Exact token counts require a named tokenizer and local encoding data; stdlib-only counts are labeled estimates.
