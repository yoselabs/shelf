"""Parsers for the formats RealGit reads: ``status v2 -z``, ``worktree list --porcelain -z``, a ``\\x1f/\\x1e`` log,
``diff --raw --numstat -z``, ``ls-tree -z``, ``push --porcelain`` and ``config --show-origin``. Pure functions on text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Final

from git_porcelain.api import Change, Sha
from git_porcelain.errors import GitUnavailable

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

__all__ = [
    "PushLine",
    "StatusV2",
    "parse_cat_file_batch",
    "parse_cat_file_blobs",
    "parse_cat_file_check",
    "parse_cat_file_trees",
    "parse_config_origin",
    "parse_diff",
    "parse_log",
    "parse_ls_tree",
    "parse_ls_tree_root",
    "parse_push",
    "parse_status",
    "parse_worktrees",
]

_UNBORN: Final = "0" * 40
_REF_LINE: Final = re.compile(r"^(?P<flag>[ +\-*=!])\t(?P<ref>[^\t]*)\t(?P<summary>.*)$")


@dataclass(frozen=True)
class StatusV2:
    head: str | None
    branch: str | None
    tracked: tuple[str, ...]
    untracked: tuple[str, ...]


def parse_status(text: str) -> StatusV2:
    """``status --porcelain=v2 --branch -z --untracked-files=all``: header lines, changed entries, untracked paths."""
    head: str | None = None
    branch: str | None = None
    tracked: list[str] = []
    untracked: list[str] = []
    records = text.split("\0")
    i = 0
    while i < len(records):
        rec = records[i]
        i += 1
        if rec.startswith("# branch.oid "):
            oid = rec.removeprefix("# branch.oid ")
            head = None if oid == "(initial)" else oid
        elif rec.startswith("# branch.head "):
            name = rec.removeprefix("# branch.head ")
            branch = None if name == "(detached)" else name
        elif rec.startswith("1 "):
            tracked.append(rec.split(" ", 8)[8])
        elif rec.startswith("u "):
            tracked.append(rec.split(" ", 10)[10])
        elif rec.startswith("2 "):
            tracked.append(rec.split(" ", 9)[9])
            if i < len(records) and records[i]:
                tracked.append(records[i])
            i += 1
        elif rec.startswith("? "):
            untracked.append(rec[2:])
    return StatusV2(head, branch, tuple(sorted(set(tracked))), tuple(sorted(untracked)))


def parse_worktrees(text: str) -> list[tuple[Path, str | None, str | None]]:
    """Complete ``worktree list --porcelain -z`` records; paths are literal, never quoted."""
    if not text or not text.endswith("\0\0"):
        msg = "git worktree list: incomplete record"
        raise GitUnavailable(msg)
    found: list[tuple[Path, str | None, str | None]] = []
    for block in text[:-2].split("\0\0"):
        records = block.split("\0")
        fields = {key: value for key, _, value in (line.partition(" ") for line in records)}
        bare = "bare" in fields
        if (
            not records[0].startswith("worktree ")
            or not fields.get("worktree")
            or len(fields) != len(records)
            or (not bare and not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", fields.get("HEAD", "")))
            or (not bare and (("branch" in fields) == ("detached" in fields)))
            or ("branch" in fields and not fields["branch"].startswith("refs/heads/"))
        ):
            msg = "git worktree list: malformed or incomplete record"
            raise GitUnavailable(msg)
        sha = fields.get("HEAD", _UNBORN)
        ref = fields.get("branch")
        found.append((Path(fields["worktree"]), None if not sha.strip("0") else sha, ref.removeprefix("refs/heads/") if ref else None))
    return found


def parse_log(text: str) -> list[tuple[Sha, int, str, str]]:
    """``log --format=%H%x1f%ct%x1f%s%x1f%b%x1e`` as ``(sha, ts, subject, body)``."""
    rows: list[tuple[Sha, int, str, str]] = []
    for chunk in text.split("\x1e"):
        record = chunk.lstrip("\n")
        if not record:
            continue
        sha, ts, subject, body = record.split("\x1f", 3)
        rows.append((Sha(sha), int(ts), subject, body.strip("\n")))
    return rows


def parse_diff(text: str) -> tuple[Change, ...]:
    """``diff --raw --numstat -z --no-renames``: the raw records give the kind, the numstat records the counts."""
    kinds: dict[str, str] = {}
    counts: dict[str, tuple[int, int]] = {}
    tokens = text.split("\0")
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok.startswith(":") and " " in tok and i < len(tokens):
            kinds[tokens[i]] = tok.rsplit(" ", 1)[1][:1]
            i += 1
        elif tok.count("\t") >= 2:
            added, deleted, path = tok.split("\t", 2)
            counts[path] = (0 if added == "-" else int(added), 0 if deleted == "-" else int(deleted))
    changes: list[Change] = []
    for path in sorted(kinds):
        kind = kinds[path] if kinds[path] in {"A", "D"} else "M"
        added, deleted = counts.get(path, (0, 0))
        changes.append(Change(path, "A" if kind == "A" else "D" if kind == "D" else "M", added, deleted))
    return tuple(changes)


def parse_ls_tree(text: str, oid: str) -> dict[str, tuple[str, Sha]]:
    """Require valid recursive ``ls-tree -r -z`` entries in emitted order, preserving full relative paths."""
    paths = _EntryPaths()
    entries: dict[str, tuple[str, Sha]] = {}
    for meta, path in _ls_tree_records(text, oid):
        entry = _ls_tree_entry({}, oid, meta, path.rpartition("/")[2])
        paths.add(path, entry[0], f"tree {oid}")
        entries[path] = entry
    return entries


def parse_ls_tree_root(text: str, oid: str) -> dict[str, tuple[str, Sha]]:
    """Require complete, unique immediate entries from ``ls-tree -z`` at the object's hash width."""
    entries: dict[str, tuple[str, Sha]] = {}
    for meta, name in _ls_tree_records(text, oid):
        entries[name] = _ls_tree_entry(entries, oid, meta, name)
    return entries


def _ls_tree_entry(entries: dict[str, tuple[str, Sha]], oid: str, meta: str, name: str) -> tuple[str, Sha]:
    fields = meta.split(" ")
    if len(fields) != 3:
        msg = f"git ls-tree: malformed tree entry in {oid}"
        raise GitUnavailable(msg)
    mode, kind, sha = fields
    entry = _tree_entry(entries, oid, mode, name, sha)
    expected_kind = "tree" if entry[0] == "040000" else "commit" if entry[0] == "160000" else "blob"
    if kind != expected_kind:
        msg = f"git ls-tree: wrong object type in {oid}"
        raise GitUnavailable(msg)
    return entry


def _ls_tree_records(text: str, oid: str) -> list[tuple[str, str]]:
    if not text:
        return []
    if not text.endswith("\0"):
        msg = f"git ls-tree: incomplete tree listing for {oid}"
        raise GitUnavailable(msg)
    records: list[tuple[str, str]] = []
    for record in text[:-1].split("\0"):
        meta, tab, name = record.partition("\t")
        if not tab:
            msg = f"git ls-tree: malformed tree entry in {oid}"
            raise GitUnavailable(msg)
        records.append((meta, name))
    return records


def _tree_entry(entries: dict[str, tuple[str, Sha]], oid: str, mode: str, name: str, sha: str) -> tuple[str, Sha]:
    _entry_name(entries, name, f"tree {oid}")
    if mode not in {"40000", "040000", "100644", "100755", "120000", "160000"} or not re.fullmatch(rf"[0-9a-f]{{{len(oid)}}}", sha):
        msg = f"git: malformed tree entry in {oid}"
        raise GitUnavailable(msg)
    return mode.zfill(6), Sha(sha)


def _entry_name(names: Collection[str], name: str, source: str) -> None:
    if not name or "/" in name or "\0" in name or name in names:
        msg = f"git: malformed entry name in {source}"
        raise GitUnavailable(msg)


def _entry_ancestors(modes: Mapping[str, str], ancestors: set[str], path: str, mode: str, source: str) -> None:
    if path in ancestors and mode != "040000":
        msg = f"git: non-tree ancestor in {source}"
        raise GitUnavailable(msg)
    ancestor = path.rpartition("/")[0]
    while ancestor:
        if ancestor in modes and modes[ancestor] != "040000":
            msg = f"git: non-tree ancestor in {source}"
            raise GitUnavailable(msg)
        ancestors.add(ancestor)
        ancestor = ancestor.rpartition("/")[0]


@dataclass
class _EntryPaths:
    siblings: dict[str, set[str]] = field(default_factory=dict)
    modes: dict[str, str] = field(default_factory=dict)
    ancestors: set[str] = field(default_factory=set)

    def add(self, path: str, mode: str, source: str) -> None:
        parent, slash, name = path.rpartition("/")
        if slash:
            for part in parent.split("/"):
                _entry_name((), part, source)
        names = self.siblings.setdefault(parent, set())
        _entry_name(names, name, source)
        _entry_ancestors(self.modes, self.ancestors, path, mode, source)
        names.add(name)
        self.modes[path] = mode


def _index_path(path: str) -> None:
    if any(part in {".", "..", ".git"} for part in path.split("/")):
        msg = "git ls-files: malformed index path component"
        raise GitUnavailable(msg)


def _ls_files_records(text: str) -> list[str]:
    if not text:
        return []
    if not text.endswith("\0"):
        msg = "git ls-files: incomplete listing"
        raise GitUnavailable(msg)
    return text[:-1].split("\0")


@dataclass(frozen=True)
class LsFile:
    tag: str
    path: str
    mode: str | None = None
    sha: Sha | None = None
    stage: str | None = None


def parse_ls_files(text: str, allowed_sources: Collection[str], oid: str | None = None, *, directory: bool = False) -> list[LsFile]:
    """Validate requested tagged listings; with ``--directory``, trailing-slash markers may contain other entries."""
    rows: list[LsFile] = []
    worktree = _EntryPaths()
    index_paths: set[str] = set()
    stages: dict[str, _EntryPaths] = {}
    path_stages: dict[str, set[str]] = {}
    for record in _ls_files_records(text):
        if len(record) < 3 or record[0] not in allowed_sources or record[0] not in "HSM?" or record[1] != " ":
            msg = "git ls-files: malformed or unrequested source tag"
            raise GitUnavailable(msg)
        tag = record[0]
        if tag == "?":
            path = record[2:]
            entry_path = path.removesuffix("/")
            _index_path(entry_path)
            if entry_path in index_paths:
                msg = "git ls-files: malformed duplicate path across sources"
                raise GitUnavailable(msg)
            mode = "040000" if directory and path.endswith("/") else "100644"
            worktree.add(entry_path, mode, "ls-files")
            rows.append(LsFile(tag, path))
            continue
        meta, tab, path = record[2:].partition("\t")
        fields = meta.split(" ")
        if not tab or len(fields) != 3 or fields[2] not in {"0", "1", "2", "3"}:
            msg = "git ls-files: malformed staged entry"
            raise GitUnavailable(msg)
        mode, sha, stage = fields
        if (tag == "M") != (stage != "0") or mode in {"40000", "040000"}:
            msg = "git ls-files: malformed stage or non-sparse index mode"
            raise GitUnavailable(msg)
        if len(sha) not in {40, 64}:
            msg = "git ls-files: malformed object id width"
            raise GitUnavailable(msg)
        if oid is None:
            oid = sha
        _index_path(path)
        if path in worktree.modes:
            msg = "git ls-files: malformed duplicate path across sources"
            raise GitUnavailable(msg)
        seen = path_stages.setdefault(path, set())
        if seen and ((stage == "0") != ("0" in seen)):
            msg = "git ls-files: malformed resolved/unresolved stage combination"
            raise GitUnavailable(msg)
        seen.add(stage)
        entry = _tree_entry({}, oid, mode, path.rpartition("/")[2], sha)
        stages.setdefault(stage, _EntryPaths()).add(path, entry[0], "ls-files")
        index_paths.add(path)
        rows.append(LsFile(tag, path, *entry, stage))
    return rows


def parse_cat_file_check(raw: bytes, name: str) -> tuple[Sha, str] | None:
    """Require one complete ``cat-file --batch-check`` reply; only an exact missing reply is absent."""
    if raw == f"{name} missing\n".encode("utf-8", "surrogateescape"):
        return None
    match = re.fullmatch(rb"([0-9a-f]{40}|[0-9a-f]{64}) (blob|tree|commit|tag) [0-9]+\n", raw)
    if match is None:
        msg = f"git cat-file: malformed batch-check reply for {name}"
        raise GitUnavailable(msg)
    return Sha(match[1].decode("ascii")), match[2].decode("ascii")


def parse_cat_file_batch(raw: bytes, count: int) -> list[bytes | None]:
    """``cat-file --batch``: per name ``<oid> <type> <size>\\n<content>\\n`` or ``<name> missing\\n``; only blobs are kept."""
    return [content for _, content in _cat_file_records(raw, count)]


def parse_cat_file_blobs(raw: bytes, names: Sequence[str]) -> dict[str, bytes]:
    """Require exactly one blob reply for every distinct requested object id, in any order."""
    return _cat_file_objects(raw, names, b"blob")


def parse_cat_file_trees(raw: bytes, names: Sequence[str]) -> dict[str, dict[str, tuple[str, Sha]]]:
    """Require one tree per requested id; decode literal names without losing bytes."""
    trees: dict[str, dict[str, tuple[str, Sha]]] = {}
    for oid, outcome in parse_cat_file_tree_outcomes(raw, names).items():
        if isinstance(outcome, GitUnavailable):
            raise outcome
        trees[oid] = outcome
    return trees


def parse_cat_file_tree_outcomes(raw: bytes, names: Sequence[str]) -> dict[str, dict[str, tuple[str, Sha]] | GitUnavailable]:
    """Account for every tree reply, retaining object failures for ordered path resolution."""
    trees: dict[str, dict[str, tuple[str, Sha]] | GitUnavailable] = {}
    for oid, content in parse_cat_file_object_outcomes(raw, names, b"tree").items():
        if isinstance(content, GitUnavailable):
            trees[oid] = content
            continue
        try:
            trees[oid] = _parse_tree(oid, content)
        except GitUnavailable as error:
            trees[oid] = error
    return trees


def _parse_tree(oid: str, content: bytes) -> dict[str, tuple[str, Sha]]:
    entries: dict[str, tuple[str, Sha]] = {}
    at = 0
    width = len(oid) // 2
    while at < len(content):
        space = content.find(b" ", at)
        end = content.find(b"\0", space + 1)
        if space < at or end < space or end + 1 + width > len(content):
            msg = f"git cat-file: malformed tree entry in {oid}"
            raise GitUnavailable(msg)
        mode = content[at:space].decode("utf-8", "surrogateescape")
        name = content[space + 1 : end].decode("utf-8", "surrogateescape")
        sha = content[end + 1 : end + 1 + width].hex()
        entries[name] = _tree_entry(entries, oid, mode, name, sha)
        at = end + 1 + width
    return entries


def _cat_file_objects(raw: bytes, names: Sequence[str], kind: bytes) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    for name, outcome in parse_cat_file_object_outcomes(raw, names, kind).items():
        if isinstance(outcome, GitUnavailable):
            raise outcome
        found[name] = outcome
    return found


def parse_cat_file_object_outcomes(raw: bytes, names: Sequence[str], kind: bytes) -> dict[str, bytes | GitUnavailable]:
    """Require exactly one reply per object, retaining missing or wrong-kind object failures."""
    pending = set(names)
    found: dict[str, bytes | GitUnavailable] = {}
    for name, content in _cat_file_records(raw, len(pending), kind):
        if name not in pending:
            msg = f"git cat-file: unexpected, duplicate or unavailable {kind.decode()} {name}"
            raise GitUnavailable(msg)
        pending.remove(name)
        found[name] = content if content is not None else GitUnavailable(f"git cat-file: unavailable {kind.decode()} {name}")
    return found


def _cat_file_records(raw: bytes, count: int, kind: bytes = b"blob") -> list[tuple[str, bytes | None]]:
    found: list[tuple[str, bytes | None]] = []
    at = 0
    for _ in range(count):
        end = raw.find(b"\n", at)
        if end < 0:
            msg = "git cat-file: incomplete batch header"
            raise GitUnavailable(msg)
        line = raw[at:end]
        header = line.rsplit(b" ", 2)
        at = end + 1
        if len(header) != 3 or not header[2].isdigit():  # "<name> missing" or "<name> ambiguous"
            name = line.rsplit(b" ", 1)[0]
            found.append((name.decode("utf-8", "surrogateescape"), None))
            continue
        size = int(header[2])
        if at + size >= len(raw) or raw[at + size : at + size + 1] != b"\n":
            msg = "git cat-file: incomplete batch content"
            raise GitUnavailable(msg)
        found.append((header[0].decode("utf-8", "surrogateescape"), raw[at : at + size] if header[1] == kind else None))
        at += size + 1
    if at != len(raw):
        msg = "git cat-file: unexpected trailing batch data"
        raise GitUnavailable(msg)
    return found


@dataclass(frozen=True)
class PushLine:
    flag: str
    ref: str
    summary: str


def parse_push(text: str) -> list[PushLine]:
    """The per-ref lines of ``push --porcelain`` (flag, ``from:to``, summary)."""
    return [PushLine(m["flag"], m["ref"], m["summary"]) for line in text.splitlines() if (m := _REF_LINE.match(line))]


def parse_config_origin(text: str, relative_to: Path) -> dict[str, tuple[str, str]]:
    """``config --show-origin --get-regexp``: lowercased key to ``(value, file)``; a relative file is made absolute."""
    found: dict[str, tuple[str, str]] = {}
    for line in text.splitlines():
        origin, tab, rest = line.partition("\t")
        if not tab:
            continue
        key, _, value = rest.partition(" ")
        where = Path(origin.removeprefix("file:"))
        found[key] = (value, str(where if where.is_absolute() else relative_to / where))
    return found
