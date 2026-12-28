from __future__ import annotations

import hashlib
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
    uv = repo.bin_dir / "uv"
    if not uv.exists():
        uv.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        uv.chmod(0o755)
    for tool in ("shellcheck", "ast-grep", "prek"):
        if not (repo.bin_dir / tool).exists():
            repo.fake_tool(repo.bin_dir / tool, "")
    for name in ("PATH", "TMPDIR", "BLUEPRINT_SYSTEM_ROOT"):
        patch.setenv(name, repo.env[name])
    patch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(repo.root.parent.resolve()))
    patch.setattr(upgrade_steps, "run_process", lambda *args, **kwargs: None)


@contextmanager
def plan_cli_env(repo: Repo) -> Generator[None]:
    with pytest.MonkeyPatch.context() as patch:
        fake_the_cli_tools(repo, patch)
        yield


def copy_of(source: Repo, into: Path) -> Repo:
    shutil.copytree(source.root.parent, into, symlinks=True)
    return Repo(into / source.root.name, into / source.bin_dir.name)


def tree_digest(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }
