"""Every file the harness writes goes through here, so nothing can land outside the harness directory.

Read access to the engine repo is unrestricted; write access is limited to ROOT (the folder that contains hx/).
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def inside(path) -> Path:
    p = Path(path).resolve()
    if p != ROOT and ROOT not in p.parents:
        raise PermissionError(f"refusing to write outside the harness directory {ROOT}: {p}")
    return p


def mkdirs(path) -> Path:
    p = inside(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_text(path, text: str) -> Path:
    p = inside(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return p


def append_line(path, line: str) -> Path:
    p = inside(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    prefix = ""
    if p.exists() and p.stat().st_size:  # an interrupted earlier write may have left a line without its newline: never glue onto it
        with open(p, "rb") as f:
            f.seek(-1, 2)
            prefix = "" if f.read(1) == b"\n" else "\n"
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(prefix + line.rstrip("\n") + "\n")
    return p


def iter_jsonl(path, with_text: bool = False, contains=None):
    """Stream a JSONL file one line at a time (constant memory). A line that does not parse (an interrupted write) is skipped with a
    loud warning naming the file and line, never silently and never fatally: append_line repairs the missing newline, so the fragment
    stays in the middle of the file. with_text=True yields (row, raw line text) so callers can fingerprint exactly what is stored.
    contains: only lines containing at least one of these substrings are parsed at all (a cheap pre-filter, e.g. a bot id; callers
    still check the parsed fields)."""
    import json
    import sys
    p = Path(path)
    if not p.exists():
        return
    needles = tuple(contains) if contains else None
    with open(p, "r", encoding="utf-8", newline="\n") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            if needles is not None and not any(n in line for n in needles):
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                print(f"hx: WARNING: skipping an unparsable line {number} of {p.name} (an interrupted write?)", file=sys.stderr)
                continue
            yield (row, line.rstrip("\n")) if with_text else row


def read_jsonl(path) -> list[dict]:
    """All rows of a JSONL file as a list (small files such as the ledger). Large result files should be streamed with iter_jsonl."""
    return list(iter_jsonl(path))


def sync_file(path) -> None:
    """Force what has been appended to disk: a batch is only called committed after this returns."""
    import os
    with open(inside(path), "ab") as handle:
        handle.flush()
        os.fsync(handle.fileno())


def copy_file(src, dst) -> Path:
    d = inside(dst)
    d.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, d)  # the source is only ever read
    return d
