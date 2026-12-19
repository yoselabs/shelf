"""One `git ls-files` per audit: tracked, untracked-not-ignored and file modes all come from one listing."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING, cast

from blueprint import model
from blueprint.model import Context, Profile
from blueprint.runner import run

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Sequence

    import pytest
    from blueprint.testing import Repo


def _ctx(repo: Repo) -> Context:
    return Context(repo.root, Profile("library", (), (), (), None), env=repo.env)


def _listings(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    started: list[tuple[str, ...]] = []
    original = cast("Callable[..., subprocess.CompletedProcess[str]]", model.subprocess.run)

    def counting(argv: Sequence[str], *args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        if "ls-files" in argv:
            started.append(tuple(argv))
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(model.subprocess, "run", counting)
    return started


def test_the_listing_tells_tracked_from_untracked_and_skips_ignored(repo: Repo) -> None:
    repo.write(".gitignore", "junk/\n")
    repo.write("a.py", "x = 1\n")
    repo.write("run.sh", "#!/bin/sh\n")
    (repo.root / "run.sh").chmod(0o755)
    repo.commit()
    repo.write("new.py", "y = 2\n")
    repo.write("junk/x.py", "z = 3\n")
    found = _ctx(repo).listing()
    assert found is not None
    assert set(found.tracked) == {".gitignore", "a.py", "run.sh"}
    assert found.untracked == ("new.py",)
    assert found.modes["run.sh"] == "100755"
    assert found.modes["a.py"] == "100644"
    assert set(found.visible) == {".gitignore", "a.py", "run.sh", "new.py"}


_GIT = shutil.which("git") or "git"


def test_the_listing_is_none_outside_a_repository(tmp_path: Path) -> None:
    env = {"PATH": str(Path(_GIT).parent), "GIT_CEILING_DIRECTORIES": str(tmp_path.parent)}
    assert Context(tmp_path, Profile("library", (), (), (), None), env=env).listing() is None


def test_a_path_with_a_tab_or_a_space_survives(repo: Repo) -> None:
    repo.write("a b.py", "x = 1\n")
    repo.write("t\tab.py", "x = 1\n")
    repo.commit()
    repo.write("u v.py", "x = 1\n")
    found = _ctx(repo).listing()
    assert found is not None
    assert {"a b.py", "t\tab.py"} <= set(found.tracked)
    assert found.untracked == ("u v.py",)


def test_the_listing_is_asked_once_per_context(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("a.py", "x = 1\n")
    repo.commit()
    started = _listings(monkeypatch)
    ctx = _ctx(repo)
    assert ctx.listing() is ctx.listing()
    assert len(started) == 1


def test_a_whole_audit_of_a_plain_repo_starts_one_ls_files(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write("justfile", "check:\n    true\n")
    repo.write("AGENTS.md", "# x\n")
    repo.commit()
    started = _listings(monkeypatch)
    run(repo.root, env=repo.env)
    assert len(started) == 1, started
