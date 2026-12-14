"""Path listings and ignore queries, NUL framed so filenames remain intact."""

from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain.real import RealRepo
from git_porcelain.real_done import unavailable
from git_porcelain.real_parse import parse_ls_files

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path


def check_ignore(repo: Path, paths: Sequence[str], *, ambient: Mapping[str, str]) -> set[str]:
    """Paths ignored by the checkout's rules, even when already tracked (``--no-index``)."""
    if not paths:
        return set()
    done = RealRepo(repo, ambient=ambient).try_run(repo, "check-ignore", "--no-index", "--stdin", "-z", stdin="\0".join(paths) + "\0")
    if done.rc not in (0, 1):
        raise unavailable(("check-ignore",), done)
    return {p for p in done.out.split("\0") if p}


def ls_files(repo: Path, *, ambient: Mapping[str, str], scope: str = "tracked") -> list[str]:
    """Sorted paths relative to the passed directory: tracked (index), untracked, ignored, or all three."""
    options = {
        "tracked": (("--cached", "--stage"), {"H", "S", "M"}),
        "untracked": (("--others", "--exclude-standard"), {"?"}),
        "ignored": (("--others", "--ignored", "--exclude-standard"), {"?"}),
        "all": (("--cached", "--others", "--stage"), {"H", "S", "M", "?"}),
    }
    if scope not in options:
        msg = f"unknown file scope: {scope!r}"
        raise ValueError(msg)
    args, sources = options[scope]
    raw = RealRepo(repo, ambient=ambient).run(repo, "ls-files", "-z", "-t", *args).raw
    text = raw.decode("utf-8", "surrogateescape")
    return sorted({entry.path for entry in parse_ls_files(text, sources)})
