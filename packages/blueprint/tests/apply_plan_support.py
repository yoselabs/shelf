"""What test_apply_plan shares: the CLI run with a repo's fake tools, and a copy of a repo built and applied once (shelf-nbmm.153)."""

from __future__ import annotations

import shutil
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest
from blueprint import upgrade_steps
from blueprint.testing import Repo

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


def fake_the_cli_tools(repo: Repo, patch: pytest.MonkeyPatch) -> None:
    """`run_cli` reads the process env, so apply ran the developer's own `mise lock` (network, ~3 s a call): a test is not an install.

    The `uv lock` / `uv sync --locked` an apply's upgrade steps start are a function call here (`test_upgrade_process.py` proves the
    real invocation): the plan tests prove what apply writes and refuses, not that uv can resolve a fixture's one-line lock.

    Patches through the caller's `patch`: a fixture passes the test's own `monkeypatch`, so its undo order matches the test's own patches of
    `run_process` (a context of its own undid first and left the test's stub behind, in every test running after it in the process).
    """
    uv = repo.bin_dir / "uv"
    if not uv.exists():  # the pinned blueprint's `uv run` is a process too: no repo here has one installed (shelf-nbmm.164)
        uv.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        uv.chmod(0o755)
    for tool in ("shellcheck", "ast-grep", "prek"):  # probed per audit, 10 to 20 starts a test; no test here judges a tool's own output
        if not (repo.bin_dir / tool).exists():
            repo.fake_tool(repo.bin_dir / tool, "")
    for name in ("PATH", "TMPDIR", "BLUEPRINT_SYSTEM_ROOT"):
        patch.setenv(name, repo.env[name])
    patch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(repo.root.parent.resolve()))
    patch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: None)


@contextmanager
def plan_cli_env(repo: Repo) -> Generator[None]:
    """`fake_the_cli_tools` for a scope no test owns (a module fixture): undone when the block ends.

    Never from a function-scoped fixture: its undo runs before the test's `monkeypatch` and restores a stub: use `fake_the_cli_tools`.
    """
    with pytest.MonkeyPatch.context() as patch:
        fake_the_cli_tools(repo, patch)
        yield


def copy_of(source: Repo, into: Path) -> Repo:
    """A repo of its own with `source`'s files, history and fake tools: a test that changes it leaves the shared one as built."""
    shutil.copytree(source.root.parent, into, symlinks=True)
    return Repo(into / source.root.name, into / source.bin_dir.name)
