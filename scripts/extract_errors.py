"""Stream a log and retain likely errors and their nearest stack frames."""

import argparse
import json
from pathlib import Path
import re


CHUNK_SIZE = 65536
PREVIEW_SIZE = 1024
FRAMES_PER_TRACE = 6
ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-_])")
FRAME = re.compile(
    r'^\s+(?:File "[^"]+", line \d+\b|at\s+\S|\.\.\. \d+ more\s*$)'
)
ROOT_ERROR = re.compile(
    r"\b(?:errors?|fatal|fail(?:ed|ures?)?|assertion(?:s|error)?|panic(?:ked)?|exceptions?)\b"
    r"|(?-i:\b[A-Za-z_]\w*(?:Error|Exception)\b)"
    r"|^\s*(?:E\s+|Caused by:|Traceback \(most recent call last\):|not ok\s+\d+\b)",
    re.IGNORECASE,
)
ZERO_COUNTS = re.compile(
    r"(?<![\w.])0\s+(?:errors?|failed|failures?|exceptions?)\b"
    r"|\b(?:errors?|failures?|exceptions?)\s*[=:]\s*0(?![\w.])"
    r"|\bno\s+(?:errors?|failures?|exceptions?)\b",
    re.IGNORECASE,
)
PASSING = re.compile(
    r"^\s*(?:pass(?:ed)?\s+|ok\s+\S|\[\s*(?:ok|passed)\s*\]|\S+::\S+\s+PASSED\b)"
    r"|\s\.{3}\s+ok\s*$"
    r"|\bassertion\s+(?:passed|succeeded)\b",
    re.IGNORECASE,
)


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def root_match(text):
    # Explicit errors also outrank passing words after a long-line fragment boundary.
    explicit = re.search(r'\b(?:[A-Za-z_]\w*(?:Error|Exception)|ERROR|FATAL|PANIC)(?=:|\s*$)', text)
    if explicit:
        return explicit
    if PASSING.search(text):
        return None
    normalized = ZERO_COUNTS.sub(lambda match: " " * len(match.group()), text)
    return ROOT_ERROR.search(normalized)


def preview(text, match_start, limit, clipped):
    start = max(0, match_start - limit // 2) if match_start >= limit else 0
    leading = "…" if start else ""
    fragment = text[start:start + limit - len(leading)]
    drop_end = clipped or start + len(fragment) < len(text)
    if drop_end:
        fragment = fragment[:max(0, limit - len(leading) - 1)] + "…"
    return (leading + fragment)[:limit], bool(start or drop_end)


def log_lines(source):
    """Yield the first fragment and any later error found in each physical line."""
    while piece := source.readline(CHUNK_SIZE):
        chars = len(piece)
        first = ANSI.sub("", piece.rstrip("\r\n"))
        is_frame = bool(FRAME.match(first))
        matched = root_match(first) if not is_frame else None
        error_text = first if matched else ""
        error_offset = matched.start() if matched else 0
        clipped = False
        overlap = first[-128:]
        while len(piece) == CHUNK_SIZE and not piece.endswith("\n"):
            piece = source.readline(CHUNK_SIZE)
            if not piece:
                break
            chars += len(piece)
            clipped = True
            if not error_text and not is_frame:
                text = overlap + ANSI.sub("", piece.rstrip("\r\n"))
                matched = root_match(text)
                if matched:
                    error_text, error_offset = text, matched.start()
                overlap = text[-128:]
        yield first, is_frame, error_text, error_offset, chars, clipped


def extract(source, max_lines, max_chars):
    roots, frames = [], []
    root_chars = frame_chars = 0
    matched_lines = input_lines = input_chars = 0
    trace_frames = None
    truncated = False
    for input_lines, (first, is_frame, error_text, offset, chars, clipped) in enumerate(log_lines(source), 1):
        input_chars += chars
        truncated |= clipped
        if error_text:
            matched_lines += 1
            trace_frames = 0
            if len(roots) < max_lines and root_chars < max_chars:
                text, shortened = preview(error_text, offset, min(PREVIEW_SIZE, max_chars - root_chars), clipped)
                roots.append({"line": input_lines, "text": text})
                root_chars += len(text)
                truncated |= shortened
        elif trace_frames is not None and is_frame:
            matched_lines += 1
            trace_frames += 1
            if trace_frames <= FRAMES_PER_TRACE and len(frames) < max_lines and frame_chars < max_chars:
                text, shortened = preview(first, 0, min(PREVIEW_SIZE, max_chars - frame_chars), clipped)
                frames.append({"line": input_lines, "text": text})
                frame_chars += len(text)
                truncated |= shortened
        elif first and not first[0].isspace():
            trace_frames = None

    output_chars = root_chars
    for frame in frames:
        if len(roots) >= max_lines or output_chars + len(frame["text"]) > max_chars:
            break
        roots.append(frame)
        output_chars += len(frame["text"])
    roots.sort(key=lambda record: record["line"])
    omitted_lines = matched_lines - len(roots)
    return {
        "errors": roots,
        "matched_lines": matched_lines,
        "omitted_lines": omitted_lines,
        "input_lines": input_lines,
        "input_chars": input_chars,
        "output_chars": output_chars,
        "truncated": truncated or bool(omitted_lines),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--max-lines", type=positive_int, default=60)
    parser.add_argument("--max-chars", type=positive_int, default=12000, help="total retained text characters")
    args = parser.parse_args()
    try:
        with args.log.open(encoding="utf-8", errors="replace", newline="\n") as source:
            report = extract(source, args.max_lines, args.max_chars)
        status = 0
    except (OSError, ValueError):
        report = {"errors": [], "error": "could not read log", "path": str(args.log)}
        status = 1
    print(json.dumps(report, separators=(",", ":")))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
