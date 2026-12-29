from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain.errors import GitUnavailable
from git_porcelain.fake_merge import merge_trees
from git_porcelain.fake_read import resolve_commit
from git_porcelain.fake_store import ancestors
from git_porcelain.history import _message
from git_porcelain.tree_merge import MergePath, TreeMerge, _resolutions

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from git_porcelain.fake_store import CheckoutState, RepoState


def merge_tree(repo: RepoState, wt: CheckoutState, ours: str, theirs: str) -> TreeMerge:
    ours, theirs = resolve_commit(repo, wt, ours), resolve_commit(repo, wt, theirs)
    shared = ancestors(repo.store, ours) & ancestors(repo.store, theirs)
    if not shared:
        msg = "refusing to merge unrelated histories"
        raise GitUnavailable(msg)
    bases = shared - {ancestor for sha in shared for ancestor in ancestors(repo.store, sha) - {sha}}
    if len(bases) != 1:
        msg = "merge_tree requires exactly one merge base"
        raise GitUnavailable(msg)
    base = next(iter(bases))
    b, o, t = (repo.store.commits[sha].files for sha in (base, ours, theirs))
    files, conflicts = merge_trees(repo, b, o, t)
    blobs = repo.store.blobs
    for path in o.keys() & t.keys():
        if (
            o[path] != t[path]
            and o[path] != b.get(path)
            and t[path] != b.get(path)
            and any(b"\0" in blobs[side[path]][:8000] for side in (b, o, t) if path in side)
        ):
            conflicts[path] = blobs[o[path]]
    files.update({path: repo.store.put_blob(data) for path, data in conflicts.items()})
    paths = {p for p in b.keys() | o.keys() | t.keys() if o.get(p) != b.get(p) and t.get(p) != b.get(p)} | conflicts.keys()
    return TreeMerge(
        base,
        ours,
        theirs,
        repo.store.put_tree(files),
        {
            p: MergePath(blobs[b[p]] if p in b else None, blobs[o[p]] if p in o else None, blobs[t[p]] if p in t else None, p in conflicts)
            for p in sorted(paths)
        },
    )


def commit_merge(
    repo: RepoState,
    merged: TreeMerge,
    resolutions: Mapping[str, bytes | None],
    message: str,
    trailers: Iterable[tuple[str, str]],
) -> str:
    _resolutions(merged, resolutions)
    files = dict(repo.store.trees[merged.tree])
    for path, data in resolutions.items():
        if data is None:
            files.pop(path, None)
        else:
            files[path] = repo.store.put_blob(data)
    return repo.store.put_commit(files, (merged.ours, merged.theirs), _message(message, trailers), repo.tick()).sha
