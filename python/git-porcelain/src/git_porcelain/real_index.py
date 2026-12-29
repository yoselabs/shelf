from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from git_porcelain.api import TreeId
from git_porcelain.revision_validation import validate_revisions

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from git_porcelain.real_protocols import RunningRepo

__all__ = ["RealIndex"]


@dataclass(frozen=True)
class RealIndex:
    _repo: RunningRepo
    _cwd: Path
    _path: str

    @classmethod
    def from_env(cls, repo: RunningRepo, environ: Mapping[str, str]) -> RealIndex:
        cwd = repo.path.absolute()
        value = environ.get("GIT_INDEX_FILE")
        if value is None:
            value = os.fsdecode(repo.run(cwd, "rev-parse", "--git-path", "index").raw.removesuffix(b"\n"))
            path = str(cwd / value)
        else:
            if not value:
                msg = "GIT_INDEX_FILE must not be empty"
                raise ValueError(msg)
            path = value if Path(value).is_absolute() else f"{Path.cwd()}/{value}"
        return cls(repo, cwd, path)

    def changed_paths(self, base: str | None = None, *, include: Sequence[str] = ()) -> tuple[str, ...]:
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
        return TreeId(self._repo.run(self._cwd, "write-tree", env={"GIT_INDEX_FILE": self._path}).out.strip())
