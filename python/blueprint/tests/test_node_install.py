from __future__ import annotations

import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest

from blueprint import render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_INSTALL_PACKAGE = '{"name":"ui","scripts":{"test":"vitest run --coverage"},"devDependencies":{"vitest":"1"}}'


def _node_install_project(repo: Repo, folder: str) -> None:
    repo.write(f"{folder}/package.json", _INSTALL_PACKAGE)
    repo.write(f"{folder}/pnpm-lock.yaml", "")
    repo.write(f"{folder}/knip.json", "{}")
    repo.declare_module(folder)


@pytest.mark.parametrize("workspace", [False, True], ids=["standalone", "workspace"])
def test_a_planted_red_in_the_second_node_part_fails_its_recipe(repo: Repo, *, workspace: bool) -> None:
    for folder in ("backend", "frontend"):
        _node_install_project(repo, folder)
        if workspace:
            (repo.root / folder / "pnpm-lock.yaml").unlink()
    if workspace:
        repo.write("package.json", '{"private":true}')
        repo.write("pnpm-workspace.yaml", "packages: [backend, frontend]\n")
        repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("frontend/planted-red", "unused export\n")
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    (repo.bin_dir / "pnpm").write_text(
        '#!/bin/sh\nif [ "$1" = install ]; then mkdir -p node_modules; exit 0; fi\n'
        'if [ -f planted-red ] || [ -f frontend/planted-red ]; then echo "planted red: frontend" >&2; exit 1; fi\n'
        "echo '{\"issues\":[]}'\n"
    )
    render.write(repo.root)
    for expected in (1, 0):
        done = subprocess.run(
            ["just", "frontend::deps"],
            cwd=repo.root,
            env=repo.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert bool(done.returncode) == bool(expected), done.stderr
        if expected:
            assert "planted red: frontend" in done.stderr
            (repo.root / "frontend/planted-red").unlink()


@pytest.mark.parametrize("workspace", [False, True], ids=["standalone", "workspace"])
def test_node_parts_install_once_per_lockfile(repo: Repo, *, workspace: bool) -> None:
    for folder in ("backend", "frontend"):
        _node_install_project(repo, folder)
        if workspace:
            (repo.root / folder / "pnpm-lock.yaml").unlink()
    if workspace:
        repo.write("mise.toml", "[tools]\n")
        repo.write("package.json", '{"private":true}')
        repo.write("pnpm-workspace.yaml", "packages: [backend, frontend]\n")
        repo.write("pnpm-lock.yaml", "")
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    (repo.bin_dir / "pnpm").write_text(
        '#!/bin/sh\nif [ "$1" = install ]; then pwd >> "$INSTALL_LOG"; mkdir -p node_modules; fi\necho \'{"issues":[]}\'\n'
    )
    render.write(repo.root)
    log = repo.root.parent / "installs"
    if workspace:
        initialized = subprocess.run(
            ["sh", ".config/blueprint/workspace-init"],
            cwd=repo.root,
            env={**repo.env, "INSTALL_LOG": str(log)},
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert initialized.returncode == 0, initialized.stderr
    done = subprocess.run(
        ["just", "backend::deps", "frontend::deps"],
        cwd=repo.root,
        env={**repo.env, "INSTALL_LOG": str(log)},
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert done.returncode == 0, done.stderr
    expected = [str(repo.root)] if workspace else [str(repo.root / "backend"), str(repo.root / "frontend")]
    assert log.read_text().splitlines() == expected
    if workspace:
        parts = render.parts(repo.root)
        inputs = tomllib.loads(parts[render.INPUTS_PART])
        for folder in ("backend", "frontend"):
            assert "pnpm-lock.yaml" in inputs[f"{folder}::test"]
        assert "--folder .." in parts[".config/blueprint/modules/backend.just"]
        repo.write("frontend/package.json", _INSTALL_PACKAGE.replace('"ui"', '"frontend"'))
        again = subprocess.run(
            ["just", "frontend::deps"],
            cwd=repo.root,
            env={**repo.env, "INSTALL_LOG": str(log)},
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert again.returncode == 0, again.stderr
        assert log.read_text().splitlines() == [str(repo.root), str(repo.root)]
