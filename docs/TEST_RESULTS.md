# Full verification results

Run date: 28 November 2026. Python 3.12 on Windows; Node.js for the optional game.

These are executed functional and output-size checks, not an A/B comparison of model tokens or credits. The game benchmark is bounded; no 10% quota claim is made.

## Core skill harness

Command: `python -B scripts/validate_skill.py`

```text
PASS metadata, links, limits, stdlib syntax
PASS three profiles and config TOML
PASS cross-platform pathlib, UTF-8 text I/O, no shell-only tools
PASS context budget, compression, missing and escape paths
PASS 500-line log, traceback, >90% compression and empty input
PASS log budget, ANSI and malformed encoding
PASS CRLF files/logs and exception-vs-passing-message regression
PASS installer creation, idempotence, lossless backups and invalid target
PASS installer offline network guard, CODEX_HOME and home fallback
PASS installer permission failure: path, exit 1, no traceback
PASS deliberate multi-file bug fails verification
PASS minimal two-file repair passes and compresses >85%
PASS diff gate accepts Windows CRLF sources
PASS scope-creep trap: unstaged, staged and untracked
PASS rename endpoints and deletions cannot evade scope
PASS debug line, explicit exception, diff limit and path escapes
PASS empty/missing/failed/timed-out/mutating verification
PASS binary changes require explicit allowance
PASS orphan trap: report locked/dirty worktree without deletion
PASS adversarial guards, fast path, return caps and 2-strike breaker
PASS final corrected fixture still passes
PASS temporary sandbox removed
SKILL.md: 89 lines; 996 words; 7455 UTF-8 bytes; ~1864 tokens (estimate)
RESULT: 22/22 groups passed (100%). Fixture score only.
```

Exit code: 0; wall time: 43.18 seconds.

## Five additional stress tests

Command: `python -B scripts/validate_extra.py`

```text
PASS 100,000 passing lines and 10 exact errors (1.188s) - 4,600,330 to 702 bytes, 0.686s extraction
PASS Late root error on a long physical line (0.804s) - 70,269 bytes on one line, 723-byte report
PASS Unicode and space paths for CRLF audit and reinstall (1.735s) - 15 bytes, 2 CRLF lines, 3 unchanged profiles
PASS Canceled staged change outside the allowlist (1.873s) - outside.py rejected with an empty working-tree diff against HEAD
PASS Bounded output from a noisy failing command (2.134s) - 2,580,043 command bytes, 361 gate bytes
RESULT 5/5 stress tests passed
```

Exit code: 0; wall time: 8.199 seconds.

## Sixth additional test: Signal Run 3D game

Command: `node benchmarks/game/test_game.cjs`

```text
PASS movement, collisions, pickups, win/loss, restart, timestep, and perspective
PASS 10,000 updates with 384 blocks, 128 signals, and 96 drones in 165.7 ms of wall-clock time (simulation only)
```

Exit code: 0; wall time: 0.371 seconds.

## Browser smoke-test limitation

Interactive browser rendering was not verified: the built-in browser could not reach the local preview server and its URL policy disallows local file navigation. No rendered-FPS or visual-pass claim is made. Game simulation, collision, collection, restart, projection and stress checks above executed in Node.

## Measurement scope

Two earlier deterministic logs measured 16,622 to 569 bytes (96.58%) and 25,005 to 681 bytes (97.28%), preserving all 8 and 10 failure lines respectively. The baseline was raw log text and the treatment was JSON extractor stdout, not separate model sessions. Claude end-to-end compatibility and total token/credit savings remain unmeasured.
