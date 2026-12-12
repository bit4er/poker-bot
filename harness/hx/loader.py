"""Bot specs, content-addressed snapshots, static lint, and a loader that copies the competition's.

Spec grammar (an optional `?NAME=VALUE,NAME=VALUE` suffix overrides top-level constants of a candidate in its snapshot copy):
    ex:NAME        an engine example, loaded in place from <engine_repo>/examples/NAME.py (read-only, hash recorded)
    cand:NAME      a harness candidate, <harness>/bots/NAME.py, snapshotted
    fixture:NAME   a harness test fixture, <harness>/fixtures/NAME.py, snapshotted
    file:PATH      any python file, snapshotted
    submission     <submission_repo>/myAI.py, snapshotted (the original is only read)
    snap:ID        an existing snapshot

Loading mirrors poker/internals/sandbox.py:347-350 (the weekly container): spec_from_file_location("myAI", path),
module_from_spec, exec_module, and the module is NOT registered in sys.modules. Source: sandbox.py:341-359.
"""
from __future__ import annotations

import ast
import datetime
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from . import paths
from .engine import sha256_bytes

HARNESS = paths.ROOT
SNAPSHOTS = HARNESS / "snapshots"


@dataclass(frozen=True)
class BotSpec:
    id: str  # canonical id stored in result rows: "ex:call" or a snapshot id
    spec: str  # what the user typed
    kind: str  # "example" or "snapshot"
    path: str  # the file that is actually loaded
    sha256: str  # hash of that file
    sandboxed: bool  # whether the weekly tournament would run it in a container (everything except the organiser's examples)
    short: str  # display stem used in entrant names


@dataclass
class Loaded:
    spec: BotSpec
    fn: object
    module: object
    error: str | None


# ---------------------------------------------------------------- spec resolution

def example_names(engine_repo) -> list[str]:
    return sorted(p.stem for p in (Path(engine_repo) / "examples").glob("*.py"))


def split_overrides(spec: str) -> tuple[str, dict[str, str]]:
    base, _, tail = spec.partition("?")
    overrides = {}
    for part in filter(None, tail.split(",")):
        k, eq, v = part.partition("=")
        if not eq or not k.isidentifier():
            raise ValueError(f"bad override {part!r} in {spec!r}; expected NAME=VALUE")
        overrides[k] = v
    return base, overrides


def resolve(spec: str, cfg: dict) -> BotSpec:
    base, overrides = split_overrides(spec)
    kind, _, name = base.partition(":")
    if base == "submission":
        return _snapshot_spec(spec, Path(cfg["submission_repo"]) / "myAI.py", "myAI", overrides)
    if kind == "ex":
        if overrides:
            raise ValueError("examples are engine-owned and cannot be overridden")
        path = Path(cfg["engine_repo"]) / "examples" / f"{name}.py"
        if not path.is_file():
            raise ValueError(f"no example bot {name!r} in {path.parent}")
        return BotSpec(f"ex:{name}", spec, "example", str(path.resolve()), sha256_bytes(path.read_bytes()), False, name)
    if kind == "cand":
        return _snapshot_spec(spec, HARNESS / "bots" / f"{name}.py", name, overrides)
    if kind == "fixture":
        return _snapshot_spec(spec, HARNESS / "fixtures" / f"{name}.py", name, overrides)
    if kind == "file":
        return _snapshot_spec(spec, Path(name), Path(name).stem, overrides)
    if kind == "snap":
        if overrides:
            raise ValueError("a snapshot is immutable: overrides cannot be applied to snap: specs")
        manifest = json.loads((SNAPSHOTS / name / "manifest.json").read_text(encoding="utf-8"))
        for fname, sha in manifest["files"].items():
            if sha256_bytes((SNAPSHOTS / name / fname).read_bytes()) != sha:
                raise RuntimeError(f"snapshot {name} was modified after it was taken ({fname})")
        return BotSpec(name, spec, "snapshot", str(SNAPSHOTS / name / manifest["main"]), content_digest(manifest["files"]), True, manifest["label"])
    raise ValueError(f"unrecognised bot spec {spec!r}")


# ---------------------------------------------------------------- snapshots

def local_deps(path: Path, seen: set[str] | None = None) -> list[str]:
    """Names of sibling .py files that `path` imports (transitively), found by static analysis."""
    seen = set() if seen is None else seen
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else []
        for name in names:
            top = name.split(".")[0]
            sibling = path.parent / f"{top}.py"
            if top not in seen and sibling.is_file() and sibling != path:
                seen.add(top)
                local_deps(sibling, seen)
    return sorted(seen)


def apply_overrides(text: str, overrides: dict[str, str]) -> str:
    """Replace the literal value of top-level `NAME = <literal>` assignments. Used to make parameter variants of a candidate."""
    if not overrides:
        return text
    if not text.isascii():
        raise ValueError("overrides need an ASCII source file")
    tree = ast.parse(text)
    lines = text.splitlines(keepends=True)
    edits = []
    for name, raw in overrides.items():
        binds = [n for n in tree.body if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))
                 or (isinstance(n, (ast.AugAssign, ast.AnnAssign)) and isinstance(n.target, ast.Name) and n.target.id == name)]
        if len(binds) != 1 or not isinstance(binds[0], ast.Assign):  # a later assignment would silently win over the override
            raise ValueError(f"{name} must be assigned exactly once at top level (found {len(binds)} bindings) to be overridden")
        node = next((n for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name), None)
        if node is None:
            raise ValueError(f"no top-level assignment to {name} to override")
        ast.literal_eval(node.value)  # the current value must be a plain literal
        new = repr(ast.literal_eval(raw))
        if node.value.lineno != node.value.end_lineno:
            raise ValueError(f"{name} is assigned over several lines")
        edits.append((node.value.lineno, node.value.col_offset, node.value.end_col_offset, new))
    for lineno, c1, c2, new in sorted(edits, reverse=True):
        line = lines[lineno - 1]
        lines[lineno - 1] = line[:c1] + new + line[c2:]
    return "".join(lines)


def _snapshot_spec(spec: str, src: Path, label: str, overrides: dict[str, str]) -> BotSpec:
    if not src.is_file():
        raise ValueError(f"no such bot file: {src}")
    files = {src.name: apply_overrides(src.read_text(encoding="utf-8"), overrides).encode("utf-8") if overrides else src.read_bytes()}
    for dep in local_deps(src):
        files[f"{dep}.py"] = (src.parent / f"{dep}.py").read_bytes()
    full = content_digest({n: sha256_bytes(b) for n, b in files.items()})  # covers the main file AND every helper module it imports
    digest = full[:12]
    tag = "".join(f"+{k}={v}" for k, v in sorted(overrides.items()))
    safe = "".join(c if c.isalnum() or c in "._=+-" else "_" for c in f"{label}{tag}")
    snap_id = f"{safe}-{digest}"
    folder = SNAPSHOTS / snap_id
    manifest_path = folder / "manifest.json"
    if manifest_path.exists():  # content-addressed and immutable: verify instead of rewriting
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for name, sha in manifest["files"].items():
            if sha256_bytes((folder / name).read_bytes()) != sha:
                raise RuntimeError(f"snapshot {snap_id} was modified after it was taken ({name})")
    else:
        folder = paths.mkdirs(folder)
        for name, data in files.items():
            paths.inside(folder / name).write_bytes(data)
        manifest = {
            "id": snap_id, "label": label, "source": str(src.resolve()), "source_sha256": sha256_bytes(src.read_bytes()),
            "overrides": overrides, "files": {n: sha256_bytes(b) for n, b in sorted(files.items())}, "main": src.name,
            "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        }
        paths.write_text(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    main = SNAPSHOTS / snap_id / src.name
    return BotSpec(snap_id, spec, "snapshot", str(main), full, True, label)


def content_digest(file_hashes: dict[str, str]) -> str:
    """One hash for a whole multi-file bot. This (not the main file's hash) is what pre-registration pins."""
    return sha256_bytes("\n".join(f"{n}:{h}" for n, h in sorted(file_hashes.items())).encode())


# ---------------------------------------------------------------- lint

GLOBAL_RANDOM = {"random", "randint", "randrange", "choice", "choices", "shuffle", "sample", "seed", "uniform", "gauss", "getrandbits"}


def lint(path) -> list[str]:
    """Static checks for the traps found in the audit. Returns human-readable findings (empty list = nothing found)."""
    path = Path(path)
    stdlib = set(sys.stdlib_module_names)
    out = []
    for p in [path] + [path.parent / f"{d}.py" for d in local_deps(path)]:
        tree = ast.parse(p.read_text(encoding="utf-8-sig"))
        future_annotations = dataclass_used = False
        for node in ast.walk(tree):
            where = f"{p.name}:{getattr(node, 'lineno', '?')}"
            if isinstance(node, ast.ImportFrom) and node.module == "random" and any(a.name in GLOBAL_RANDOM for a in node.names):
                out.append(f"{where} imports functions from the global random module; use a private random.Random")
            if isinstance(node, ast.Import) and any(a.name == "random" and a.asname for a in node.names):
                out.append(f"{where} imports random under another name, which hides uses of the global random module from this check")
            if isinstance(node, ast.ExceptHandler):
                if node.type is None:
                    out.append(f"{where} bare except swallows the engine's TimeLimitExceeded (a BaseException)")
                elif isinstance(node.type, ast.Name) and node.type.id == "BaseException":
                    out.append(f"{where} except BaseException swallows the engine's TimeLimitExceeded")
            if isinstance(node, ast.ImportFrom) and node.module == "__future__" and any(a.name == "annotations" for a in node.names):
                future_annotations = True
            if (isinstance(node, ast.ImportFrom) and node.module == "dataclasses") or (isinstance(node, ast.Import) and any(a.name == "dataclasses" for a in node.names)):
                dataclass_used = True
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for name in [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]:
                    top = name.split(".")[0]
                    if top and top not in stdlib and top != "poker" and not (p.parent / f"{top}.py").is_file():
                        out.append(f"{where} imports {top!r}, which is not in the standard library (the tournament image has no numpy)")
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "random" and node.attr in GLOBAL_RANDOM:
                out.append(f"{where} uses the global random module; use a private random.Random")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("print", "open", "exit", "quit"):
                out.append(f"{where} calls {node.func.id}()")
        if future_annotations and dataclass_used:
            out.append(f"{p.name}: 'from __future__ import annotations' together with dataclasses fails to load in the tournament container (module not in sys.modules)")
    return out


# ---------------------------------------------------------------- loading

def _problem_raiser(engine, message: str):
    def fn(state):
        raise engine.BotProblem(message)
    return fn


def load(engine, spec: BotSpec, module_name: str = "myAI", strict: bool | None = None) -> Loaded:
    """Load a bot the way sandbox.serve does. A bot that fails to load plays check/fold forever, as in the weekly tournament
    (sandbox.py:274-281, 355-357): it raises BotProblem on every call, which the engine counts as a bad action."""
    path = Path(spec.path)
    folder = str(path.parent)
    before = set(sys.modules)
    added = folder not in sys.path
    if added:
        sys.path.append(folder)  # sandbox.py:344-345 appends the bot's folder so it can import files next to it
    module = None
    error = None
    try:
        module_spec = importlib.util.spec_from_file_location(module_name, path)
        module = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(module)  # deliberately NOT registered in sys.modules, as sandbox.py:347-349
        fn = module.myAI
        if not callable(fn):
            raise TypeError("myAI isn't a function")
    except KeyboardInterrupt:
        raise
    except BaseException as e:  # sandbox.py:355 catches BaseException here
        error = f"couldn't be loaded: {type(e).__name__}: {e}"[:200]
        fn = None
    finally:
        if added:
            sys.path.remove(folder)
        for name in set(sys.modules) - before:  # fresh state per load: forget helper modules the bot imported from its own folder
            f = getattr(sys.modules[name], "__file__", None)
            if f and Path(f).resolve().parent == path.parent.resolve():
                del sys.modules[name]
    if error is not None:
        if not spec.sandboxed:
            raise SystemExit(f"hx: example bot {spec.id} {error}")
        fn = _problem_raiser(engine, error)
    else:
        if strict is not None and hasattr(module, "_STRICT"):
            module._STRICT = strict
        if spec.kind == "snapshot":  # an override that did not take effect must not be attributed to a variant that never ran
            manifest = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))
            for name, raw in manifest.get("overrides", {}).items():
                if getattr(module, name, object()) != ast.literal_eval(raw):
                    raise RuntimeError(f"override {name}={raw} of {spec.id} is not in effect (the module has {getattr(module, name, '<missing>')!r})")
    return Loaded(spec, fn, module, error)
