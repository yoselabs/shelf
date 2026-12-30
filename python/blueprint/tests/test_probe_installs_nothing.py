from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.model_types import Context
from blueprint.profile import detect, load_state
from blueprint.tools.mise import NO_AUTO_INSTALL

from blueprint import init

if TYPE_CHECKING:
    from blueprint.testing import Repo

_SAYS = '#!/bin/sh\necho "$PWD|$MISE_AUTO_INSTALL|$MISE_EXEC_AUTO_INSTALL|$MISE_NOT_FOUND_AUTO_INSTALL"\n'
_OFF = "|false|false|false"


def _says(repo: Repo, name: str, script: str = _SAYS) -> None:
    repo.bin_dir.joinpath(name).write_text(script, encoding="utf-8")
    repo.bin_dir.joinpath(name).chmod(0o755)


def _allowing(repo: Repo) -> dict[str, str]:
    return {**repo.env, **dict.fromkeys(NO_AUTO_INSTALL, "true")}


def test_an_audit_probe_runs_with_auto_install_off(repo: Repo) -> None:
    _says(repo, "probed")
    ctx = Context(repo=repo.root, profile=detect(repo.root, load_state(repo.root)), env=_allowing(repo))
    done = ctx.run("probed")
    assert done is not None
    assert done.stdout.strip().endswith(_OFF)


def test_the_version_init_pins_is_asked_in_that_repo_with_auto_install_off(repo: Repo) -> None:
    _says(repo, "biome", '#!/bin/sh\n[ "$PWD" = "$WANTED" ] && [ "$MISE_EXEC_AUTO_INSTALL" = false ] && echo 2.6.8\n')
    env = {**_allowing(repo), "WANTED": str(repo.root.resolve())}
    assert init._installed_version("biome", env, repo.root) == "2.6.8"


def test_init_pins_biome_from_the_release_the_standard_uses(repo: Repo) -> None:
    _says(repo, "biome", "#!/bin/sh\necho 'Version: 2.6.8'\n")
    repo.write("loose.js", "export {};\n")
    repo.commit()
    init._write_mise(repo.root, detect(repo.root, load_state(repo.root)), repo.env, commands=True, hooks=False)
    written = (repo.root / ".config" / "mise.toml").read_text(encoding="utf-8")
    assert '"github:biomejs/biome" = { version = "2.6.8", bin = "biome", version_prefix = "@biomejs/biome@" }' in written


@pytest.mark.parametrize("tool", ["uv", "uvx", "pnpm", "npm", "mise"])
@pytest.mark.parametrize("action", ["install", "lock", "sync"])
def test_real_installs_fail_before_launch(tool: str, action: str) -> None:
    with pytest.raises(AssertionError, match="real package install forbidden in tests"):
        subprocess.run([tool, action], env={"PATH": "/no-test-package-tools"}, check=False, timeout=1)


def test_fake_installer_is_allowed_at_the_process_boundary(repo: Repo) -> None:
    repo.fake_tool(repo.bin_dir / "uv", "fake install")
    done = subprocess.run(["uv", "sync"], env=repo.env, capture_output=True, text=True, check=False, timeout=1)
    assert done.returncode == 0
    assert done.stdout.strip() == "fake install"


@pytest.mark.parametrize(
    "argv",
    [
        ["sh", "-c", "uv sync"],
        ["sh", "-c", "echo ready; uv sync"],
        ["env", "uv", "lock"],
        ["env", "-u", "PYTHONPATH", "uv", "lock"],
        ["/no-test-package-tools/npm", "install"],
    ],
)
def test_real_installs_cannot_bypass_the_guard_with_a_shell_or_absolute_path(argv: list[str]) -> None:
    with pytest.raises(AssertionError, match="real package install forbidden in tests"):
        subprocess.run(argv, env={"PATH": "/no-test-package-tools"}, check=False, timeout=1)
