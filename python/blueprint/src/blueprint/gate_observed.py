from __future__ import annotations

import hashlib
import json
import os
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Reads", "digest", "load", "parse", "prune", "save", "tree_state"]

KEEP = 5
_IGNORED = frozenset({"__pycache__", ".venv", "node_modules", ".git", ".claude", ".cache", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
_SHELL_ARGS = 8
_PAIR = 2


@dataclass(frozen=True)
class Reads:
    files: tuple[str, ...] = ()
    dirs: tuple[str, ...] = ()
    trees: tuple[str, ...] = ()

    def to_json(self) -> dict[str, list[str]]:
        return {"files": list(self.files), "dirs": list(self.dirs), "trees": list(self.trees)}


def tree_state(porcelain: str) -> str:
    kept = [
        entry
        for entry in porcelain.split("\0")
        if entry and not (_IGNORED & set(entry[3:].split("/")) or entry[3:].rsplit("/", 1)[-1].startswith(".coverage"))
    ]
    return "\0".join(kept)


def _name(unit: str, static: str) -> str:
    return f"{unit}-{static}.reads.json"


def _relative(raw: str, roots: tuple[Path, ...]) -> str | None:
    path = Path(raw)
    for root in roots:
        try:
            parts = path.relative_to(root).parts
        except ValueError:
            continue
        if not parts or _IGNORED & set(parts) or parts[-1].startswith(".coverage"):
            return None
        return "/".join(parts)
    return None


def parse(log: Path, repo: Path) -> Reads | str:
    roots = tuple(dict.fromkeys([repo, repo.resolve()]))
    files: set[str] = set()
    dirs: set[str] = set()
    trees: set[str] = set()
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    for line in text.splitlines():
        kind, _, value = line.partition("\t")
        if kind == "r" and (rel := _relative(value, roots)) is not None:
            files.add(rel)
        elif kind == "d" and (rel := _relative(value, roots)) is not None:
            dirs.add(rel)
        elif kind == "p":
            refusal = _spawn(value, roots, files, trees)
            if refusal:
                return refusal
    return Reads(tuple(sorted(files)), tuple(sorted(dirs)), tuple(sorted(trees)))


_PURE_GIT = frozenset({"--version", "--exec-path", "--html-path", "version"})
_SYSTEM = frozenset({"uname", "ps", "hostname", "whoami", "id", "pgrep", "pkill", "sleep", "true", "false", "date", "nproc", "sysctl"})


def _inside(path: Path, roots: tuple[Path, ...]) -> bool:
    return path in roots or _relative(str(path), roots) is not None


def _git_home(cwd: str, words: list[str]) -> tuple[Path, list[str]]:
    home, rest = Path(cwd), list(words)
    while len(rest) >= _PAIR and rest[0] == "-C":
        home /= rest[1]
        rest = rest[2:]
    return home, rest


def _benign_git(words: list[str], cwd: str, roots: tuple[Path, ...]) -> bool:
    home, rest = _git_home(cwd, words)
    if not _inside(home, roots):
        return True
    if rest[:1] == ["init"]:
        targets = [word for word in rest[1:] if not word.startswith("-")]
        return bool(targets) and not _inside(Path(cwd) / targets[0], roots)
    return bool(rest) and (rest[0] in _PURE_GIT or rest[:2] == ["rev-parse", "--local-env-vars"])


def _spawn(value: str, roots: tuple[Path, ...], files: set[str], trees: set[str]) -> str:
    cwd, _, rest = value.partition("\t")
    recorded, _, rest = rest.partition("\t")
    exe, _, args = rest.partition("\t")
    try:
        words = shlex.split(args)
    except ValueError:
        words = args.split()
    name = Path(exe).name
    if name == "git" or exe.endswith("/git"):
        refused = not _benign_git(words, cwd, roots)
    elif name.startswith("python") or exe == sys.executable:
        refused = recorded != "1"
    else:
        refused = name not in _SYSTEM and _inside(Path(cwd), roots)
    if refused:
        return f"a program was started that the record cannot follow: {exe} {args}".strip()
    for word in [exe, *words[:_SHELL_ARGS]]:
        if not word or word.startswith("-"):
            continue
        absolute = Path(word) if Path(word).is_absolute() else Path(cwd) / word
        if (rel := _relative(str(absolute), roots)) is None:
            continue
        trees.add(rel if absolute.is_dir() else str(Path(rel).parent))
        if absolute.is_file():
            files.add(rel)
    return ""


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except IsADirectoryError:
        return "dir"
    except OSError:
        return "-"


def _listing(path: Path) -> str:
    try:
        names = sorted(entry.name for entry in os.scandir(path) if entry.name not in _IGNORED and not entry.name.startswith(".coverage"))
    except OSError:
        return "-"
    return hashlib.sha256("\0".join(names).encode()).hexdigest()


def _tree(path: Path) -> str:
    digest = hashlib.sha256()
    for root, subs, names in os.walk(path):
        subs[:] = sorted(sub for sub in subs if sub not in _IGNORED)
        for name in sorted(names):
            if name.startswith(".coverage"):
                continue
            file = Path(root) / name
            digest.update(str(file.relative_to(path)).encode() + b"\0" + _file_hash(file).encode() + b"\0")
    return digest.hexdigest()


def digest(repo: Path, static: str, reads: Reads) -> str:
    out = hashlib.sha256(static.encode())
    for kind, items, measure in (("f", reads.files, _file_hash), ("d", reads.dirs, _listing), ("t", reads.trees, _tree)):
        for rel in items:
            out.update(f"\0{kind}\0{rel}\0{measure(repo / rel)}".encode())
    return out.hexdigest()[:32]


def load(cache: Path, unit: str, static: str) -> Reads | None:
    try:
        data = json.loads((cache / _name(unit, static)).read_text(encoding="utf-8"))
        return Reads(tuple(map(str, data["files"])), tuple(map(str, data["dirs"])), tuple(map(str, data["trees"])))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(cache: Path, unit: str, static: str, reads: Reads) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / _name(unit, static)
    partial = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    partial.write_text(json.dumps(reads.to_json()), encoding="utf-8")
    partial.replace(target)
    prune(cache, unit)


def prune(cache: Path, unit: str) -> None:
    found = sorted(cache.glob(f"{unit}-{'?' * 32}.reads.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in found[KEEP:]:
        old.unlink(missing_ok=True)
