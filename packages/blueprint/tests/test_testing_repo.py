"""`blueprint.testing.Repo.create` is on the path of ~900 tests: one git process per repo, not three (Defender scans every start)."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from blueprint.testing import Repo

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_a_created_repo_has_a_committer_identity_and_starts_one_git_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    starts: list[list[str]] = []
    real = subprocess.run

    def counting(cmd: list[str], *args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        starts.append(list(cmd))
        return real(cmd, *args, **kwargs)  # type: ignore[call-overload,no-any-return]

    monkeypatch.setattr("blueprint.testing.subprocess.run", counting)
    repo = Repo.create(tmp_path / "repo", tmp_path / "bin")
    monkeypatch.undo()

    assert len(starts) == 1
    assert repo.git("config", "user.email").strip() == "t@example.invalid"
    assert repo.git("config", "user.name").strip() == "t"
    assert repo.git("symbolic-ref", "--short", "HEAD").strip() == "main"
