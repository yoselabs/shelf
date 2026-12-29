from __future__ import annotations

import hashlib
import os
import shutil
from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from blueprint.model import REGISTRY, passing
from blueprint.testing import Repo

from blueprint import runner, status, upgrade_steps

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


def audit_checks(patch: pytest.MonkeyPatch, *row_ids: str) -> None:
    selected = [chk for chk in REGISTRY if chk.id in row_ids or any(row in row_ids for row in chk.fix_rows)]
    patch.setattr(runner, "REGISTRY", selected)


def fake_the_cli_tools(repo: Repo, patch: pytest.MonkeyPatch) -> None:
    home = repo.bin_dir.parent / "home"
    home.mkdir(exist_ok=True)
    repo.env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    uv = repo.bin_dir / "uv"
    if not uv.exists():
        uv.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        uv.chmod(0o755)
    for tool in ("shellcheck", "ast-grep", "prek"):
        if not (repo.bin_dir / tool).exists():
            repo.fake_tool(repo.bin_dir / tool, "")
    for name in ("PATH", "TMPDIR", "BLUEPRINT_SYSTEM_ROOT", "HOME", "XDG_CONFIG_HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"):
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
    repo = Repo(into / source.root.name, into / source.bin_dir.name)
    for name in ("bd", "bd.remotes", "pnpm", "uv"):
        path = repo.bin_dir / name
        if path.is_file() and not path.is_symlink():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            path.write_text(text.replace(str(source.root.parent), str(into)), encoding="utf-8")
    return repo


def prepare_applied(repo: Repo) -> None:
    before = list(REGISTRY)
    try:
        REGISTRY[:] = [replace(c, run=lambda _ctx: passing("a fresh clone passes")) if c.id == "gate.clean-clone" else c for c in REGISTRY]
        with plan_cli_env(repo):
            planned = status.judged(repo.root, repo.env, audit=False, concern=None)
            found = status.build(repo.root, repo.env, planned.run, planned.fixable)
            assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    finally:
        REGISTRY[:] = before


def tree_digest(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }
