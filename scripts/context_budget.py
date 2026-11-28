"""Audit a bounded set of context files and report stale Git worktrees."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from threading import Timer


MAX_ENTRIES = 20
CHUNK_SIZE = 65536


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def audit_file(path, name, max_bytes, token_budget):
    scanned = newlines = 0
    last_byte = b""
    # Raw bytes are required for byte counts; text reads use UTF-8 replacement.
    with path.open("rb") as source:
        size = os.fstat(source.fileno()).st_size
        while scanned < max_bytes:
            chunk = source.read(min(CHUNK_SIZE, max_bytes - scanned))
            if not chunk:
                break
            scanned += len(chunk)
            newlines += chunk.count(b"\n")
            last_byte = chunk[-1:]
    estimated_tokens = (size + 3) // 4
    return {
        "path": name,
        "bytes": size,
        "lines": newlines + bool(last_byte and last_byte != b"\n"),
        "estimated_tokens": estimated_tokens,
        "oversized": size > max_bytes or estimated_tokens > token_budget,
        "truncated": scanned < size,
    }


def porcelain_fields(stream):
    field = bytearray()
    while chunk := stream.read(CHUNK_SIZE):
        pieces = chunk.split(b"\0")
        for piece in pieces[:-1]:
            field.extend(piece[:CHUNK_SIZE - len(field)])
            yield os.fsdecode(bytes(field))
            field.clear()
        field.extend(pieces[-1][:CHUNK_SIZE - len(field)])
    if field:
        yield os.fsdecode(bytes(field))


def audit_worktrees(root):
    report = {"candidates": [], "omitted": 0}
    try:
        process = subprocess.Popen(
            ["git", "-C", str(root), "worktree", "list", "--porcelain", "-z"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return {**report, "status": "unavailable"}

    def kill_if_running():
        if process.poll() is None:
            process.kill()

    timeout = Timer(5, kill_if_running)
    record = {}
    timeout.start()
    try:
        with process.stdout as stream:
            for field in porcelain_fields(stream):
                key, _, value = field.partition(" ")
                if key in {"worktree", "prunable", "locked"}:
                    record[key] = value
                if field or "worktree" not in record:
                    continue
                path = record.pop("worktree")
                try:
                    missing = not Path(path).is_dir()
                except OSError:
                    missing = False
                if missing or record:
                    if len(report["candidates"]) < MAX_ENTRIES:
                        report["candidates"].append({"path": path, "missing": missing, **record})
                    else:
                        report["omitted"] += 1
                record = {}
        status = process.wait()
    finally:
        timeout.cancel()
    return report if status == 0 else {"candidates": [], "omitted": 0, "status": "unavailable"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--max-bytes", type=positive_int, default=1000000)
    parser.add_argument("--token-budget", type=positive_int, default=4000)
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_intermixed_args()
    report = {
        "files": [],
        "omitted": 0,
        "error_count": 0,
        "errors": [],
        "estimate": "ceil(file bytes / 4); lines count the scanned prefix when truncated",
    }

    def error(name, reason):
        report["error_count"] += 1
        if len(report["errors"]) < MAX_ENTRIES:
            report["errors"].append({"path": name, "error": reason})

    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise NotADirectoryError
    except (OSError, RuntimeError):
        error(str(args.root), "root is not an accessible directory")
        print(json.dumps(report, separators=(",", ":")))
        return 1

    defaults = [
        Path(name) for name in ("AGENTS.md", "SKILL.md")
        if (root / name).exists() or (root / name).is_symlink()
    ]
    paths = dict.fromkeys([*defaults, *args.paths])
    seen = set()
    for relative_path in paths:
        name = relative_path.as_posix()
        if relative_path.anchor:
            error(name, "expected a relative path")
            continue
        try:
            path = (root / relative_path).resolve()
            if not path.is_relative_to(root):
                error(name, "path escapes root")
            elif not path.is_file():
                error(name, "file missing or not a regular file")
            elif path not in seen:
                seen.add(path)
                if len(report["files"]) == MAX_ENTRIES:
                    report["omitted"] += 1
                else:
                    report["files"].append(audit_file(path, name, args.max_bytes, args.token_budget))
        except (OSError, RuntimeError, ValueError):
            error(name, "could not read file")
    report["worktrees"] = audit_worktrees(root)
    print(json.dumps(report, separators=(",", ":")))
    return int(bool(report["error_count"]))


if __name__ == "__main__":
    raise SystemExit(main())
