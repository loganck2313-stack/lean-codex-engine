#!/usr/bin/env python3
"""Review a task diff from a clean, committed starting point.

Isolate existing edits before starting the task. The gate compares with HEAD
and has no way to distinguish preexisting edits from task edits on allowed paths.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
import sys
import tempfile


DEBUG = re.compile(
    rb"\bdebugger\s*(?:;|(?://.*)?$)|"
    rb"\b(?:(?:console\s*\.\s*(?:log|debug)|[\w.]+\s*\.\s*debug|"
    rb"(?:pdb|ipdb)\s*\.\s*set_trace|breakpoint|debug|print)\s*\()"
)
HUNK = re.compile(rb"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
DIFF_OPTIONS = ["--no-ext-diff", "--no-textconv", "--find-renames", "--no-color",
                "--ignore-submodules=none"]
GIT_ROOT_OVERRIDES = {"GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                      "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE"}
MAX_ISSUES = 20


class GateError(Exception):
    pass


def relative_path(value):
    parts = value.split("/")
    if (not value or "\\" in value or "\0" in value or PureWindowsPath(value).drive
        or any(part in {"", ".", ".."} for part in parts)
        or (os.name == "nt" and any(":" in part for part in parts))):
        raise GateError(f"Expected an exact repository-relative path: {value!r}")
    return PurePosixPath(value)


def safe_path(root, value):
    candidate = root.joinpath(*relative_path(value).parts)
    try:
        candidate.resolve().relative_to(root)
    except (ValueError, RuntimeError, OSError) as error:
        raise GateError("Path resolves outside the repository or cannot be resolved") from error
    return candidate


def last_output(stream):
    stream.seek(0, os.SEEK_END)
    stream.seek(max(0, stream.tell() - 4096))
    lines = stream.read().decode("utf-8", errors="replace").splitlines()
    meaningful = [line.strip() for line in lines if line.strip()]
    return " | ".join(line[:180] for line in meaningful[-3:])


def git(root, *args, output=None):
    with tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(
                ["git", "--no-optional-locks", "--literal-pathspecs", "-c",
                 "core.fsmonitor=false", "-c", "core.quotePath=false", *args],
                cwd=root, stdin=subprocess.DEVNULL,
                env={key: value for key, value in os.environ.items() if key not in GIT_ROOT_OVERRIDES},
                stdout=subprocess.PIPE if output is None else output,
                stderr=errors, timeout=60, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise GateError(f"Git could not run {args[0]}: {error}") from error
        if result.returncode:
            raise GateError(f"Git {args[0]} failed: {last_output(errors)}")
        return result.stdout


def records(data):
    return data.split(b"\0")[:-1]


def changed_files(root, view):
    changes = {}
    entries = iter(records(git(root, "diff", *DIFF_OPTIONS, "--numstat", "-z", *view, "--")))
    for entry in entries:
        added, removed, path = entry.split(b"\t", 2)
        endpoints = (path,) if path else (next(entries), next(entries))
        changes[tuple(map(os.fsdecode, endpoints))] = None if added == b"-" else int(added) + int(removed)
    return changes


def tracked_index(root):
    raw = git(root, "ls-files", "-v", "--stage", "-z")
    entries = {}
    for record in records(raw):
        metadata, encoded_path = record.split(b"\t", 1)
        flag, mode, object_id, stage = metadata.split()
        path = os.fsdecode(encoded_path)
        if flag == b"S" or flag.islower():
            raise GateError(f"Git index masks working-tree changes to {path!r}")
        if stage != b"0":
            raise GateError(f"Resolve the unmerged index entry at {path!r} before running the gate")
        entries[path] = (mode, object_id)
    return raw, entries


def untracked_files(root):
    return [os.fsdecode(path) for path in records(git(root, "ls-files", "-z", "--others", "--exclude-standard"))]


def added_lines(root, endpoints, view):
    with tempfile.TemporaryFile() as patch:
        git(root, "diff", *DIFF_OPTIONS, "--unified=0", *view, "--", *endpoints, output=patch)
        patch.seek(0)
        line_number = None
        for line in patch:
            hunk = HUNK.match(line)
            if hunk:
                line_number = int(hunk[1])
            elif line_number is not None and line.startswith(b"+"):
                yield line_number, line[1:]
                line_number += 1
            elif line_number is not None and line.startswith(b" "):
                line_number += 1


def check_index_link(root, path, entry):
    if entry and entry[0] == b"120000":
        target = os.fsdecode(git(root, "cat-file", "blob", entry[1].decode("ascii")))
        try:
            (root / path).parent.joinpath(target).resolve().relative_to(root)
        except (OSError, RuntimeError, ValueError) as error:
            raise GateError("Staged symbolic link resolves outside the repository") from error


def inspect_new_file(path, limit):
    # Binary detection and hashing intentionally retain bytes; decoding uses UTF-8 replacement.
    if path.is_symlink():
        return 1, []
    if not path.is_file():
        raise GateError("Cannot review an untracked path that is not a regular file")
    with path.open("rb") as stream:
        if b"\0" in stream.read(8000):
            return None, []
        stream.seek(0)
        debug_lines = []
        number = 0
        for number, line in enumerate(stream, 1):
            if number > limit:
                break
            if DEBUG.search(line):
                debug_lines.append(number)
        return number, debug_lines


def fingerprint(root):
    index_bytes, index = tracked_index(root)
    digest = hashlib.sha256()
    digest.update(git(root, "rev-parse", "--verify", "HEAD^{commit}"))
    digest.update(index_bytes)
    paths = sorted(set(index) | set(untracked_files(root)))
    for value in paths:
        path = root.joinpath(*relative_path(value).parts)
        digest.update(os.fsencode(value) + b"\0")
        path.parent.resolve().relative_to(root)
        try:
            mode = path.lstat().st_mode
        except (FileNotFoundError, NotADirectoryError):
            digest.update(b"missing\0")
            continue
        digest.update(f"{mode:o}\0".encode("ascii"))
        if stat.S_ISLNK(mode):
            digest.update(hashlib.sha256(os.fsencode(os.readlink(path))).digest())
        elif stat.S_ISREG(mode):
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
        elif index.get(value, (None,))[0] == b"160000" and path.is_dir():
            if (path / ".git").exists():
                digest.update(fingerprint(path))
        elif not stat.S_ISDIR(mode):
            raise GateError(f"Cannot fingerprint non-regular path {value!r}")
    return digest.digest()


def report(issues):
    def single_line(value):
        return "".join(character if character.isprintable() else repr(character)[1:-1]
                       for character in str(value))[:650]

    for number, (path, line, message) in enumerate(issues[:MAX_ISSUES], 1):
        print(f"{number}. [CRITICAL] {single_line(path)}:{line} {single_line(message)}")
    if len(issues) > MAX_ISSUES:
        print(f"{MAX_ISSUES + 1}. [CRITICAL] .:1 {len(issues) - MAX_ISSUES} additional issues")
    return 1


def review(root, head, options):
    _, index = tracked_index(root)
    views = [(head,), ("--cached", head), ()]
    changes = [changed_files(root, view) for view in views]
    untracked = untracked_files(root)
    paths = {path for change in changes for endpoints in change for path in endpoints}
    paths.update(untracked)
    issues = []
    for value in sorted(paths):
        try:
            safe_path(root, value)
            check_index_link(root, value, index.get(value))
        except GateError as error:
            issues.append((value, 1, error))
        if value not in options.allow:
            issues.append((value, 1, "Changed path is outside the allowlist"))
    if issues:
        return issues

    counts = [sum(count for count in change.values() if count is not None) for change in changes]
    total = max(counts[0], counts[1] + counts[2])
    binaries = {endpoints[-1] for change in changes for endpoints, count in change.items() if count is None}
    debug = set()
    for value in untracked:
        if total > options.max_lines:
            break
        count, debug_lines = inspect_new_file(root / value, options.max_lines - total)
        if count is None:
            binaries.add(value)
        else:
            total += count
            debug.update((value, line) for line in debug_lines)
    if total > options.max_lines:
        issues.append((".", 1, f"Diff exceeds the {options.max_lines}-line limit"))
    issues.extend((path, 1, "Binary change requires --allow-binary")
                  for path in sorted(binaries - options.allow_binary))
    if issues:
        return issues

    for view, change in zip(views, changes):
        for endpoints, count in change.items():
            if count:
                debug.update((endpoints[-1], line) for line, content in added_lines(root, endpoints, view)
                             if DEBUG.search(content))
    issues.extend((path, line, "Added debug output or breakpoint requires --allow-debug")
                  for path, line in sorted(debug - options.allow_debug))
    issues.extend((path, line, "Debug allowance did not match an added debug line")
                  for path, line in sorted(options.allow_debug - debug))
    return issues


def verify(root, argv, timeout):
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=output,
                                    stderr=subprocess.STDOUT, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            outcome = f"Verification timed out after {timeout:g}s"
        except (OSError, ValueError) as error:
            outcome = f"Verification could not start: {error}"
        else:
            if result.returncode == 0:
                return None
            outcome = f"Verification exited with status {result.returncode}"
        excerpt = last_output(output)
        return f"{outcome} | {excerpt}" if excerpt else outcome


class GateParser(argparse.ArgumentParser):
    def error(self, message):
        raise GateError(message)


def run():
    parser = GateParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Git repository root")
    parser.add_argument("--allow", action="append", required=True, metavar="PATH")
    parser.add_argument("--allow-binary", action="append", default=[], metavar="PATH")
    parser.add_argument("--allow-debug", action="append", default=[], metavar="PATH:LINE")
    parser.add_argument("--max-lines", type=int, default=200)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--verify-json", required=True, metavar="ARGV")
    options = parser.parse_args()
    root = Path(options.root).resolve(strict=True)
    if not root.is_dir():
        raise GateError("--root must be a directory")
    if options.max_lines < 0 or not 0 < options.timeout < float("inf"):
        raise GateError("--max-lines must be nonnegative and --timeout must be finite and positive")
    argv = json.loads(options.verify_json)
    if (not isinstance(argv, list) or not argv or
        not all(isinstance(item, str) and "\0" not in item for item in argv) or not argv[0]):
        raise GateError("--verify-json must contain a nonempty JSON array of command arguments")
    if git(root, "rev-parse", "--is-inside-work-tree", "--show-prefix").splitlines() != [b"true", b""]:
        raise GateError("--root must be the top level of a Git working tree")
    try:
        head = git(root, "rev-parse", "--verify", "HEAD^{commit}").strip().decode("ascii")
    except GateError as error:
        raise GateError(f"A committed HEAD is required: {error}") from error

    options.allow = set(options.allow)
    options.allow_binary = set(options.allow_binary)
    debug_entries = set()
    for entry in options.allow_debug:
        path, _, line = entry.rpartition(":")
        if not line.isascii() or not line.isdecimal() or int(line) < 1 or path not in options.allow:
            raise GateError(f"--allow-debug must name an allowed PATH:LINE: {entry!r}")
        debug_entries.add((path, int(line)))
    options.allow_debug = debug_entries
    if not options.allow_binary <= options.allow:
        raise GateError("--allow-binary must name an allowed path")
    for path in options.allow:
        try:
            safe_path(root, path)
        except GateError as error:
            return report([(path, 1, error)])

    before = fingerprint(root)
    issues = review(root, head, options)
    if issues:
        return report(issues)
    outcome = verify(root, argv, options.timeout)
    after = fingerprint(root)
    if before != after:
        issues.append((".", 1, "Repository contents changed during diff review or verification"))
    if outcome:
        issues.append((".", 1, outcome))
    if issues:
        return report(issues)
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(run())
    except (GateError, OSError, ValueError) as error:
        sys.exit(report([(".", 1, error)]))
