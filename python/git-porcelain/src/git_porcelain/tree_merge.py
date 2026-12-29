from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from typing import TYPE_CHECKING, Unpack

from git_porcelain.errors import GitUnavailable, RefRace, UnmergedPaths
from git_porcelain.history import _config_args, _identity_env, _message
from git_porcelain.real import RealRepo
from git_porcelain.real_done import unavailable
from git_porcelain.revision_validation import validate_revisions

if TYPE_CHECKING:
    from collections.abc import Mapping

    from git_porcelain.operation_options import MergeCommitOptions

__all__ = ["MergePath", "TreeMerge", "advance_merge", "commit_merge", "merge_tree"]

_MIN_GIT = (2, 38)


@dataclass(frozen=True)
class MergePath:
    base: bytes | None
    ours: bytes | None
    theirs: bytes | None
    conflicted: bool


@dataclass(frozen=True)
class TreeMerge:
    base: str
    ours: str
    theirs: str
    tree: str
    paths: Mapping[str, MergePath]

    def __post_init__(self) -> None:
        object.__setattr__(self, "paths", MappingProxyType(dict(self.paths)))


def _resolutions(merged: TreeMerge, resolutions: Mapping[str, bytes | None]) -> None:
    unknown = resolutions.keys() - merged.paths.keys()
    if unknown:
        msg = f"resolutions contain paths outside the merge: {sorted(unknown)!r}"
        raise ValueError(msg)
    unresolved = tuple(p for p, entry in merged.paths.items() if entry.conflicted and p not in resolutions)
    if unresolved:
        msg = f"unresolved merge paths: {unresolved!r}"
        raise UnmergedPaths(msg, unresolved)
    if any(data is not None and not isinstance(data, bytes) for data in resolutions.values()):
        msg = "resolutions must contain bytes or None"
        raise TypeError(msg)


def _single_merge_base(reader: RealRepo, ours: str, theirs: str) -> str:
    repo = reader.path
    version = reader.run(repo, "--version").out
    number = re.search(r"\b(\d+)\.(\d+)", version)
    if number is None or tuple(map(int, number.groups())) < _MIN_GIT:
        msg = f"merge_tree requires Git >= 2.38, found {version.strip()!r}"
        raise GitUnavailable(msg)
    bases = reader.try_run(repo, "merge-base", "--all", ours, theirs)
    if bases.rc == 1 and not bases.raw and not bases.err:
        msg = "refusing to merge unrelated histories"
        raise GitUnavailable(msg)
    if bases.rc:
        raise unavailable(("merge-base",), bases)
    common = bases.out.splitlines()
    if len(common) != 1:
        msg = "merge_tree requires exactly one merge base"
        raise GitUnavailable(msg)
    return common[0]


def merge_tree(repo: Path, ours: str, theirs: str, *, ambient: Mapping[str, str]) -> TreeMerge:
    validate_revisions(ours, theirs)
    reader = RealRepo(repo, ambient=ambient)
    base = _single_merge_base(reader, ours, theirs)
    ours, theirs = str(reader.commit(ours)), str(reader.commit(theirs))
    args = (
        "-c",
        "merge.renames=false",
        "-c",
        "merge.renormalize=false",
        "merge-tree",
        "--write-tree",
        "-z",
        "--name-only",
        "--no-messages",
        ours,
        theirs,
    )
    done = reader.try_run(repo, *args)
    if done.rc not in {0, 1}:
        raise unavailable(args, done)
    parts = done.raw.decode("utf-8", "surrogateescape").split("\0")
    fields = [p for p in parts if p]
    if not fields:
        msg = "merge-tree returned no tree"
        raise GitUnavailable(msg)
    tree, *conflicts = fields
    if (done.rc == 1) != bool(conflicts):
        msg = "merge-tree returned a malformed result"
        raise GitUnavailable(msg)

    def changed(side: str) -> set[str]:
        raw = reader.run(repo, "diff", "--no-renames", "--no-ext-diff", "--name-only", "-z", base, side, "--").raw
        return {p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p}

    paths = sorted((changed(ours) & changed(theirs)) | set(conflicts))
    trees = [reader.tree(rev) for rev in (base, ours, theirs)]
    if any(t is None for t in trees):
        msg = "merge revision has no tree"
        raise GitUnavailable(msg)
    contents = [
        {p: reader.run(repo, "cat-file", "blob", t.files[p][1]).raw if p in t.files else None for p in paths}
        for t in trees
        if t is not None
    ]
    return TreeMerge(
        base,
        ours,
        theirs,
        tree,
        {p: MergePath(contents[0][p], contents[1][p], contents[2][p], p in conflicts) for p in paths},
    )


def commit_merge(
    repo: Path,
    merged: TreeMerge,
    resolutions: Mapping[str, bytes | None],
    **options: Unpack[MergeCommitOptions],
) -> str:
    validate_revisions(merged.tree, merged.ours, merged.theirs, merged.base)
    resolutions = dict(resolutions)
    _resolutions(merged, resolutions)
    reader = RealRepo(repo, ambient=options["ambient"])
    cfg = [*_config_args(options.get("config")), "-c", "core.hooksPath=/dev/null"]
    trees = [reader.tree(rev) for rev in (merged.tree, merged.ours, merged.theirs, merged.base)]
    modes = {p: mode for tree in reversed(trees) if tree is not None for p, (mode, _) in tree.files.items()}
    with TemporaryDirectory(prefix="git-porcelain-merge-") as folder:
        env = {"GIT_INDEX_FILE": str(Path(folder) / "index"), **_identity_env(options["author"], options["committer"])}
        reader.run(repo, *cfg, "read-tree", merged.tree, env=env)
        records: list[str] = []
        for path, data in resolutions.items():
            if data is None:
                records.append(f"0 {'0' * len(merged.ours)}\t{path}\0")
            else:
                mode = modes.get(path, "100644")
                if mode not in {"100644", "100755", "120000"}:
                    msg = f"cannot resolve non-blob path {path!r} (mode {mode})"
                    raise ValueError(msg)
                blob = reader.run(
                    repo,
                    *cfg,
                    "hash-object",
                    "-w",
                    "--stdin",
                    stdin=data.decode("utf-8", "surrogateescape"),
                    env=env,
                ).out.strip()
                records.append(f"{mode} {blob}\t{path}\0")
        if records:
            reader.run(repo, *cfg, "update-index", "-z", "--index-info", stdin="".join(records), env=env)
        tree = reader.run(repo, *cfg, "write-tree", env=env).out.strip()
        return reader.run(
            repo,
            *cfg,
            "commit-tree",
            "--no-gpg-sign",
            tree,
            "-p",
            merged.ours,
            "-p",
            merged.theirs,
            "-F",
            "-",
            stdin=_message(options["message"], options.get("trailers", ())),
            env=env,
        ).out.strip()


def advance_merge(repo: Path, merged: TreeMerge, sha: str, *, ambient: Mapping[str, str]) -> None:
    validate_revisions(sha)
    reader = RealRepo(repo, ambient=ambient)
    if reader.commit("HEAD") != merged.ours:
        msg = f"HEAD is no longer the merge's ours ({merged.ours})"
        raise RefRace(msg)
    target = str(reader.commit(sha))
    reader.run(
        repo,
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "maintenance.auto=false",
        "merge",
        "--ff-only",
        "--no-verify",
        "--no-autostash",
        "--no-overwrite-ignore",
        "--",
        target,
    )
