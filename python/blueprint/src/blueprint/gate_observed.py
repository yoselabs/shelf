from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import stat
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["Reads", "digest", "load", "parse", "prune", "save", "tree_state"]

KEEP = 5
_IGNORED = frozenset({"__pycache__", ".venv", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
_VOLATILE_ENV = frozenset({"PWD", "OLDPWD", "SHLVL", "_", "PYTHONPATH"})
_VOLATILE_PREFIXES = ("GATE_", "COVERAGE_", "PYTEST_", "BLUEPRINT_OBSERVE_")
_TEMPS = tuple({p.rstrip("/") + "/" for p in (tempfile.gettempdir(), "/tm" + "p", "/var/t" + "mp", "/private/var/folders")})
_PURE_GIT = frozenset({"--version", "--exec-path", "--html-path", "version"})
_SYSTEM = frozenset({"uname", "ps", "hostname", "whoami", "id", "pgrep", "pkill", "sleep", "true", "false", "date", "nproc", "sysctl"})
_ISOLATING = frozenset("IES")
_PAIR = 2


@dataclass(frozen=True)
class Reads:
    files: tuple[str, ...] = ()
    shapes: tuple[str, ...] = ()
    listed: tuple[str, ...] = ()
    stats: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    trees: tuple[str, ...] = ()
    outside: tuple[str, ...] = ()
    outside_listed: tuple[str, ...] = ()
    outside_stats: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()


def tree_state(porcelain: str) -> str:
    kept = [
        entry
        for entry in porcelain.split("\0")
        if entry and not (_IGNORED & set(entry[3:].split("/")) or entry[3:].rsplit("/", 1)[-1].startswith(".coverage"))
    ]
    return "\0".join(kept)


def _name(unit: str, static: str) -> str:
    return f"{unit}-{static}.reads.json"


_VENV_OWN = frozenset({"lib", "lib64", "bin", "include", "pyvenv.cfg", "Scripts", "share"})


def _is_output(parts: tuple[str, ...]) -> bool:
    last = parts[-1] if parts else ""
    if parts[:1] == (".venv",) and (len(parts) == 1 or parts[1] in _VENV_OWN):
        return True
    return bool((_IGNORED - {".venv"}) & set(parts)) or last == ".coverage" or last.startswith(".coverage.")


class _Parsed:
    def __init__(self, repo: Path, since: float = 0.0) -> None:
        self.since = since
        self.roots = tuple(dict.fromkeys([repo, repo.resolve()]))
        self.sets: dict[str, set[str]] = {key: set() for key in Reads.__dataclass_fields__}
        self.begun: set[str] = set()
        self.ended: set[str] = set()
        self.refusal = ""

    def relative(self, raw: str) -> tuple[str, ...] | None:
        path = Path(raw)
        for root in self.roots:
            try:
                return path.relative_to(root).parts
            except ValueError:
                continue
        return None

    def _made_here(self, raw: str) -> bool:
        if not self.since or not raw.startswith(_TEMPS):
            return False
        try:
            return Path(raw).lstat().st_mtime >= self.since
        except OSError:
            return True

    def refuse(self, why: str) -> None:
        self.refusal = self.refusal or why

    def put(self, kind: str, raw: str) -> None:
        parts = self.relative(raw)
        names = {
            "r": ("files", "outside"),
            "d": ("listed", "outside_listed"),
            "i": ("shapes", ""),
            "e": ("stats", "outside_stats"),
            "q": ("kinds", "outside_stats"),
        }[kind]
        if parts is None:
            if raw.endswith((".pyc", ".pyo")) or "/__pycache__/" in raw or self._made_here(raw):
                return
            if names[1]:
                self.sets[names[1]].add(raw)
            return
        if parts and parts[0] == ".git":
            if kind in "rd":
                self.refuse("its tests read git's own files")
            return
        if _is_output(parts):
            return
        rel = "/".join(parts) or "."
        self.sets[names[0]].add(rel)
        if kind == "r":
            self.sets["shapes"].add("/".join(parts[:-1]) or ".")


def parse(log: Path, repo: Path, since: float = 0.0) -> Reads | str:
    state = _Parsed(repo, since)
    text = log.read_text(encoding="utf-8", errors="surrogateescape") if log.is_file() else ""
    for line in text.splitlines():
        kind, _, value = line.partition("\t")
        if kind == "b":
            state.begun.add(value)
        elif kind == "z":
            state.ended.add(value)
        elif kind in {"r", "d", "i", "e", "q"}:
            state.put(kind, value)
        elif kind == "x":
            state.refuse(value)
        elif kind == "p":
            state.refuse(_spawn(value, state))
    if not state.begun or state.begun != state.ended:
        state.refuse("a process of the run left no complete record")
    if not state.sets["files"]:
        state.refuse("the run recorded no read at all")
    if state.refusal:
        return state.refusal
    return Reads(**{key: tuple(sorted(values)) for key, values in state.sets.items()})


def _flags(words: list[str]) -> set[str]:
    found: set[str] = set()
    for word in words:
        if not word.startswith("-") or word.startswith("--") or word == "-":
            break
        found |= set(word[1:])
        if {"c", "m"} & set(word[1:]):
            break
    return found


def _git_refusal(words: list[str], cwd: str, holds: str, state: _Parsed) -> str:
    home, rest = Path(cwd), list(words)
    while len(rest) >= _PAIR and rest[0] == "-C":
        home /= rest[1]
        rest = rest[2:]
    pointed = any(w.startswith(("--git-dir", "--work-tree")) for w in words)
    touching = [w for w in rest[1:] if not w.startswith("-") and state.relative(str(home / w)) is not None]
    inside = state.relative(str(home)) is not None
    pure = bool(rest) and (rest[0] in _PURE_GIT or rest[:2] == ["rev-parse", "--local-env-vars"])
    return "" if not (pointed or touching or holds == "1" or (inside and not pure)) else "git was pointed at the repository"


def _spawn(value: str, state: _Parsed) -> str:
    cwd, recorded, holds, exe, args = [*value.split("\t", 4), "", "", "", ""][:5]
    try:
        words = shlex.split(args)
    except ValueError:
        words = args.split()
    state.sets["tools"].add(exe)
    name = Path(exe).name
    inside = state.relative(cwd) is not None
    if name == "git":
        refusal = _git_refusal(words, cwd, holds, state)
    elif name.startswith("python") or Path(exe).resolve() == Path(sys.executable).resolve():
        refusal = "" if recorded == "1" and not _ISOLATING & _flags(words) else "a Python program was started without the recorder"
    elif name in _SYSTEM:
        refusal = ""
    else:
        refusal = "a program was started that the record cannot follow" if inside or holds == "1" else ""
    if refusal:
        return f"{refusal}: {exe} {args}".strip()
    for word in [exe, *words]:
        if not word or word.startswith("-"):
            continue
        absolute = Path(word) if Path(word).is_absolute() else Path(cwd) / word
        if (parts := state.relative(str(absolute))) is not None and not _is_output(parts):
            rel = "/".join(parts)
            state.sets["trees"].add(rel if absolute.is_dir() else "/".join(parts[:-1]) or ".")
            if absolute.is_file():
                state.sets["files"].add(rel)
    return ""


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except IsADirectoryError:
        return "dir"
    except OSError:
        return "-"


_CODE = (
    ".py",
    ".pyi",
    ".pth",
    ".so",
    ".pyd",
    ".toml",
    ".cfg",
    ".ini",
    ".json",
    ".dist-info",
    ".egg-info",
    ".egg-link",
    ".egg",
    ".whl",
    ".zip",
)


def _entry(entry: os.DirEntry[str], *, sizes: bool, code_only: bool) -> str | None:
    if entry.name in _IGNORED:
        return None
    kind = "d" if entry.is_dir(follow_symlinks=False) else "l" if entry.is_symlink() else "f"
    if code_only and kind == "f" and not entry.name.endswith(_CODE):
        return None
    size = entry.stat(follow_symlinks=False).st_size if sizes and kind == "f" else 0
    return f"{entry.name}\0{kind}\0{size}"


def _entries(path: Path, *, sizes: bool, code_only: bool = False) -> str:
    try:
        found = [one for entry in os.scandir(path) if (one := _entry(entry, sizes=sizes, code_only=code_only))]
    except OSError:
        return "-"
    return hashlib.sha256("\n".join(sorted(found)).encode()).hexdigest()


def _signature(path: Path) -> str:
    try:
        done = path.stat()
    except OSError:
        return "-"
    return f"{stat.S_IFMT(done.st_mode)}:{done.st_size if stat.S_ISREG(done.st_mode) else 0}"


def _tree(path: Path) -> str:
    out = hashlib.sha256()
    for root, subs, names in os.walk(path):
        subs[:] = sorted(sub for sub in subs if sub not in _IGNORED)
        for name in sorted(names):
            file = Path(root) / name
            if not _is_output((name,)):
                out.update(f"{file.relative_to(path)}\0{_file_hash(file)}\0".encode())
    return out.hexdigest()


def _tool(name: str) -> str:
    found = shutil.which(name) if not Path(name).is_absolute() else name
    try:
        real = Path(found).resolve() if found else None
        done = real.stat() if real else None
    except OSError:
        return "-"
    return f"{real}:{done.st_size}:{done.st_mtime_ns}" if real and done else "-"


def _environment(env: Mapping[str, str]) -> str:
    kept = sorted((k, v) for k, v in env.items() if k not in _VOLATILE_ENV and not k.startswith(_VOLATILE_PREFIXES))
    return hashlib.sha256(json.dumps(kept).encode()).hexdigest()


def _inside(repo: Path, reads: Reads) -> hashlib._Hash:
    out = hashlib.sha256()
    for rel in reads.files:
        out.update(f"\0f\0{rel}\0{_file_hash(repo / rel)}".encode())
    for rel in reads.shapes:
        out.update(f"\0s\0{rel}\0{_entries(repo / rel, sizes=False, code_only=True)}".encode())
    for rel in reads.listed:
        out.update(f"\0l\0{rel}\0{_entries(repo / rel, sizes=True)}".encode())
    for rel in reads.stats:
        out.update(f"\0e\0{rel}\0{_signature(repo / rel)}".encode())
    for rel in reads.kinds:
        out.update(f"\0q\0{rel}\0{_signature(repo / rel).split(':')[0]}".encode())
    for rel in reads.trees:
        out.update(f"\0t\0{rel}\0{_tree(repo / rel)}".encode())
    return out


def digest(repo: Path, static: str, reads: Reads, env: Mapping[str, str]) -> str:
    out = _inside(repo, reads)
    out.update(static.encode() + b"\0env\0" + _environment(env).encode())
    for path in reads.outside:
        out.update(f"\0of\0{path}\0{_file_hash(Path(path))}".encode())
    for path in reads.outside_listed:
        out.update(f"\0ol\0{path}\0{_entries(Path(path), sizes=True)}".encode())
    for path in reads.outside_stats:
        out.update(f"\0oe\0{path}\0{_signature(Path(path))}".encode())
    for name in reads.tools:
        out.update(f"\0x\0{name}\0{_tool(name)}".encode())
    return out.hexdigest()[:32]


def load(cache: Path, unit: str, static: str) -> Reads | None:
    try:
        data = json.loads((cache / _name(unit, static)).read_text(encoding="utf-8"))
        return Reads(**{key: tuple(map(str, data.get(key, ()))) for key in Reads.__dataclass_fields__})
    except (OSError, ValueError, TypeError):
        return None


def save(cache: Path, unit: str, static: str, reads: Reads) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / _name(unit, static)
    partial = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    partial.write_text(json.dumps({key: list(values) for key, values in asdict(reads).items()}), encoding="utf-8")
    partial.replace(target)
    prune(cache, unit)


def prune(cache: Path, unit: str) -> None:
    found = sorted(cache.glob(f"{unit}-{'?' * 32}.reads.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in found[KEEP:]:
        old.unlink(missing_ok=True)
