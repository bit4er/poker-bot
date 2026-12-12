"""Imports the research engine (the poker-bot repo) read-only, and fingerprints it.

Nothing here writes to the engine repo. Bytecode writing is switched off before the first engine import so Python does not
create __pycache__ folders inside the repo, and git is only ever asked read-only questions (GIT_OPTIONAL_LOCKS=0 stops it
refreshing the index).
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def load_engine(repo) -> SimpleNamespace:
    """Import the engine's public and internal modules from `repo`. Returns a namespace of what the harness uses."""
    sys.dont_write_bytecode = True
    repo = Path(repo).resolve()
    if not (repo / "poker" / "internals" / "tournament.py").is_file():
        raise SystemExit(f"hx: {repo} does not look like the poker engine repo (no poker/internals/tournament.py)")
    if not sys.path or sys.path[0] != str(repo):
        sys.path.insert(0, str(repo))

    import poker  # noqa: F401  (resolved from `repo` because it is first on sys.path)
    from poker.action import Action
    from poker.card import Card, Rank, Suit
    from poker.game_state import GameState
    from poker.player import Blind, MyPlayer, Player
    from poker.internals import engine as engine_mod
    from poker.internals import hand as hand_mod
    from poker.internals import sandbox as sandbox_mod
    from poker.internals import score as score_mod
    from poker.internals import tournament as tournament_mod
    from poker.internals.rules import Rules

    # poker/ has no __init__.py, so it is a namespace package: poker.__file__ is None and __path__ is what says where it came from
    # (the venv's editable install adds a path-hook marker entry that is not a directory; only real directories count)
    roots = {Path(p).resolve() for p in poker.__path__ if Path(p).is_dir()}
    if roots != {repo / "poker"}:
        raise SystemExit(f"hx: poker was imported from {sorted(map(str, roots))}, expected only {repo / 'poker'}. Refusing to run against a different engine.")

    return SimpleNamespace(
        repo=repo, Action=Action, Card=Card, Rank=Rank, Suit=Suit, GameState=GameState, Blind=Blind, MyPlayer=MyPlayer, Player=Player,
        engine=engine_mod, hand=hand_mod, sandbox=sandbox_mod, score_mod=score_mod, tournament=tournament_mod, Rules=Rules,
        Tournament=tournament_mod.Tournament, BotProblem=sandbox_mod.BotProblem,
    )


def source_files(repo) -> list[Path]:
    repo = Path(repo)
    # examples/ is included on purpose: the example bots are the opponents of EX13/DUP28/DUP50, so editing one changes the experiment
    files = sorted((repo / "poker").rglob("*.py")) + sorted((repo / "examples").glob("*.py")) + [repo / "poker" / "internals" / "rules.yaml", repo / "pyproject.toml"]
    return [f for f in files if f.is_file() and "__pycache__" not in f.parts]


def fingerprint(repo) -> dict:
    """sha256 over the engine sources and rules.yaml: results recorded under different fingerprints must not be pooled."""
    repo = Path(repo).resolve()
    per_file = {str(f.relative_to(repo)).replace("\\", "/"): sha256_file(f) for f in source_files(repo)}
    combined = sha256_bytes("\n".join(f"{k}:{v}" for k, v in sorted(per_file.items())).encode())
    return {"sha256": combined, "files": per_file, "git": git_info(repo)}


def git_info(repo) -> dict:
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")

    def run(*args):
        try:
            out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, timeout=20)
            return out.stdout.strip() if out.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    head = run("rev-parse", "HEAD")
    remote = run("remote", "get-url", "origin")
    dirty = None
    if head:
        try:
            dirty = subprocess.run(["git", "-C", str(repo), "diff", "--quiet", "HEAD"], env=env, timeout=20).returncode != 0
        except (OSError, subprocess.SubprocessError):
            dirty = None
    return {"head": head, "origin": remote, "tracked_files_differ_from_head": dirty}


def fs_manifest(root, skip_dirs=("__pycache__",)) -> dict[str, list[int]]:
    """{relative path: [size, mtime_ns]} for every file under root, used to prove a run wrote nothing there."""
    root = Path(root)
    manifest = {}
    if not root.exists():
        return manifest
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for name in filenames:
            p = Path(dirpath) / name
            try:
                st = p.stat()
            except OSError:
                continue
            manifest[str(p.relative_to(root)).replace("\\", "/")] = [st.st_size, st.st_mtime_ns]
    return manifest


def diff_manifest(before: dict, after: dict) -> dict:
    return {
        "added": sorted(set(after) - set(before)),
        "removed": sorted(set(before) - set(after)),
        "changed": sorted(k for k in set(before) & set(after) if before[k] != after[k]),
    }
