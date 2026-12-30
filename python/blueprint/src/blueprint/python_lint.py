from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from blueprint import code_files, comment_ban, comment_sources
from blueprint.tools.ruff import FILES

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class Changed(Protocol):
    def __call__(self, repo: Path, globs: list[str], configs: tuple[str, ...], *, scope: str) -> list[str] | None: ...


class Judge(Protocol):
    def __call__(self, folder: Path, targets: list[str], *, only_these: bool, reader: comment_sources.Reader | None = None) -> int: ...


@dataclass(frozen=True)
class Lint:
    anchor: Callable[[Path], tuple[Path, str]]
    code: Callable[[Path, str], list[str] | None]
    changed: Changed
    everywhere: Callable[[Path], str]
    judge: Judge
    call_tool: Callable[[list[str], Path], int]
    formatter: Callable[[Path], list[str]]
    spelling: tuple[Callable[[Path], int], Callable[[Path], int]]

    def lint(self, repo: Path, *, only_changed: bool) -> int:
        reader = comment_sources.Reader(lambda: comment_sources.python_sources(self.anchor(repo)[0]))
        linted = self._judged_files(repo, only_changed=only_changed, reader=reader)
        spell, spell_changed = self.spelling
        spelled = spell_changed(repo) if only_changed else spell(repo)
        return linted or spelled or comment_ban.judge(self.anchor(repo)[0], reader=reader)

    def _judged_files(self, repo: Path, *, only_changed: bool, reader: comment_sources.Reader) -> int:
        files = self.code(repo, code_files.PYTHON)
        if files is None:
            sys.stderr.write("lint: git cannot list the files of this repository\n")
            return 2
        targets = files
        if only_changed:
            picked = self.changed(repo, [self.everywhere(repo)], FILES, scope="changed")
            if picked is not None:
                targets = [f for f in files if f in set(picked)]
        if not targets:
            sys.stdout.write("skipped lint: no Python file changed\n")
            return 0
        sys.stdout.write(f"gate-note: {len(targets)} files\n")
        checked = self.judge(repo, targets, only_these=only_changed, reader=reader)
        ruff = self.formatter(repo)
        judged = code_files.laid_out(targets, repo)
        formatted = (
            self.call_tool([*ruff, "format", "--check", "--extend-exclude", "*.md", "--no-force-exclude", *judged], repo) if judged else 0
        )
        return checked or formatted
