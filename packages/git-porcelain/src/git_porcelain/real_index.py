"""An index selected at a hook's edge, shared by affected-path reads and staged-tree capture."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from git_porcelain.api import TreeId
from git_porcelain.revision_validation import validate_revisions

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from git_porcelain.real import RealRepo

__all__ = ["RealIndex"]


@dataclass(frozen=True)
class RealIndex:
    """A live index at a fixed path, not a snapshot. Obtain it through ``RealRepo.index_from_env``.

    Paths outside the repository are accepted, as by Git. Calls never stage working files or create commits.
    ``tree`` writes tree objects and may update Git's index cache; a concurrent index writer is not locked
    across separate calls to ``changed_paths`` and ``tree``.
    """

    _repo: RealRepo
    _cwd: Path
    _path: str

    @classmethod
    def from_env(cls, repo: RealRepo, environ: Mapping[str, str]) -> RealIndex:
        """Bind before changing directory: Git interprets a hook's relative index from its working directory."""
        cwd = repo.path.absolute()
        value = environ.get("GIT_INDEX_FILE")
        if value is None:
            value = os.fsdecode(repo.run(cwd, "rev-parse", "--git-path", "index").raw.removesuffix(b"\n"))
            path = str(cwd / value)
        else:
            if not value:
                msg = "GIT_INDEX_FILE must not be empty"
                raise ValueError(msg)
            # Keep Git's spelling, including a trailing slash and symlink/.. components.
            path = value if Path(value).is_absolute() else f"{Path.cwd()}/{value}"
        return cls(repo, cwd, path)

    def changed_paths(self, base: str | None = None, *, include: Sequence[str] = ()) -> tuple[str, ...]:
        """Sorted repository-relative paths changed from ``base`` to this index. Default: HEAD, or the empty
        tree on an unborn branch. ``include`` selects literal paths or directories; empty selects all.
        Renames are represented by their deleted and added paths. Every call reads the current index."""
        validate_revisions(*(() if base is None else (base,)))
        out = self._repo.run(
            self._cwd,
            "--literal-pathspecs",
            "diff",
            "--cached",
            "--name-only",
            "--no-renames",
            "--no-ext-diff",
            "-z",
            *(() if base is None else (base,)),
            "--",
            *include,
            env={"GIT_INDEX_FILE": self._path},
        ).raw.decode("utf-8", "surrogateescape")
        return tuple(sorted(p for p in out.split("\0") if p))

    def tree(self) -> TreeId:
        """Write and return this index's staged tree (``write-tree``), never the working files.
        Read it with ``repo.tree(id)``; create a commit with ``repo.commit_tree`` and caller-chosen identity
        and parents. Git failures, including an unmerged index, raise the runner's typed exceptions."""
        return TreeId(self._repo.run(self._cwd, "write-tree", env={"GIT_INDEX_FILE": self._path}).out.strip())
