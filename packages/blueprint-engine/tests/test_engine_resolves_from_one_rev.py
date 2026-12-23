"""A consumer names `blueprint-engine` with one git source and gets every engine package from that one commit.

uv resolves a git package's `workspace = true` siblings at the parent's own URL and ref, so no per-package source list exists to write or
keep. The workspace under test is this one, committed to a scratch git repo: no network, an empty uv cache, so the engine's closure must
also stay free of third-party packages.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import blueprint

_PACKAGES = Path(blueprint.__file__).resolve().parents[2].parent  # packages/, beside the engine package: no root file is read
_SHELF_ROOT = '[tool.uv.workspace]\nmembers = ["packages/*"]\n\n[tool.uv.sources]\n'  # as the shelf root: every member by name
_ENGINE_PROJECT = """\
[project]
name = "engine-consumer"
version = "0"
requires-python = ">=3.12"
dependencies = ["blueprint-engine"]

[tool.uv]
package = false

[tool.uv.sources]
blueprint-engine = {{ git = "{url}", subdirectory = "packages/blueprint-engine", tag = "engine-probe" }}
"""


def _run(command: str, *args: str, cwd: Path, env: dict[str, str]) -> str:
    executable = shutil.which(command)
    assert executable, f"{command} is not on PATH"
    done = subprocess.run([executable, *args], cwd=cwd, env=env, capture_output=True, text=True, check=False, timeout=120)
    assert done.returncode == 0, f"{command} {' '.join(args)}\n{done.stderr}"
    return done.stdout.strip()


def _hermetic_env(home: Path) -> dict[str, str]:
    inherited = {name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "UV_"))}
    return inherited | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "XDG_CONFIG_HOME": str(home / "config"),
        "UV_CACHE_DIR": str(home / "uv-cache"),
        "UV_PYTHON": sys.executable,
        "UV_PYTHON_DOWNLOADS": "never",
    }


def _shelf_repo(root: Path, env: dict[str, str]) -> Path:
    """The workspace's package manifests under a workspace root, committed and tagged: all a lock reads."""
    members = sorted(_PACKAGES.glob("*/pyproject.toml"))
    for manifest in members:
        target = root / "packages" / manifest.parent.name / "pyproject.toml"
        target.parent.mkdir(parents=True)
        shutil.copyfile(manifest, target)
    sources = "".join(f"{manifest.parent.name} = {{ workspace = true }}\n" for manifest in members)
    (root / "pyproject.toml").write_text(_SHELF_ROOT + sources, encoding="utf-8")
    _run("git", "init", "-q", cwd=root, env=env)
    _run("git", "add", "-A", cwd=root, env=env)
    _run("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "shelf", cwd=root, env=env)
    _run("git", "tag", "engine-probe", cwd=root, env=env)
    return root


def test_one_source_locks_the_whole_engine_at_one_commit(tmp_path: Path) -> None:
    env = _hermetic_env(tmp_path)
    shelf = _shelf_repo(tmp_path / "shelf", env)
    consumer = tmp_path / "consumer"
    consumer.mkdir()
    (consumer / "pyproject.toml").write_text(_ENGINE_PROJECT.format(url=shelf.as_uri()), encoding="utf-8")

    _run("uv", "lock", "--offline", cwd=consumer, env=env)

    locked = tomllib.loads((consumer / "uv.lock").read_text(encoding="utf-8"))["package"]
    sources = {package["name"]: package["source"].get("git", "") for package in locked if package["name"] != "engine-consumer"}
    meta = tomllib.loads((shelf / "packages/blueprint-engine/pyproject.toml").read_text(encoding="utf-8"))
    declared = {requirement.split(">")[0] for requirement in meta["project"]["dependencies"]}
    assert set(sources) == declared | {"blueprint-engine"}
    assert {url.rpartition("#")[2] for url in sources.values()} == {_run("git", "rev-parse", "HEAD", cwd=shelf, env=env)}
