"""shelf-qoh5.2: shellcheck reads every shell file, whatever its ending, and the step exists wherever one is tracked."""

from __future__ import annotations

import shutil
import tomllib
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

import pytest
from blueprint import gate_shell, render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_BAD = "#!/usr/bin/env bash\necho $1\n"


@pytest.mark.parametrize("path", ["tools/hooks/run.sh", ".hsh/run.sh", "tools/hooks/pre-commit", "t/x.bats", "evals/scaffold.bash"])
def test_shellcheck_reads_the_file(repo: Repo, capfd: pytest.CaptureFixture[str], path: str) -> None:
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck is not installed")
    repo.write("ok.sh", "#!/usr/bin/env bash\necho ok\n")
    assert gate_shell.shellcheck(repo.root, whole=True) == 0
    repo.write(path, _BAD)
    assert gate_shell.shellcheck(repo.root, whole=True) != 0
    assert path in capfd.readouterr().out


def test_one_shebang_script_renders_the_step_and_starts_it(repo: Repo) -> None:
    repo.write("tools/hooks/pre-commit", _BAD)
    parts = render.parts(repo.root)
    assert "blueprint gate shellcheck" in parts[".config/blueprint/shell.just"]
    assert '"scripts"' in parts[".config/blueprint/base.just"]
    inputs = tomllib.loads(parts[".config/blueprint/step-inputs.toml"])["scripts"]
    assert any(fnmatchcase("tools/hooks/pre-commit", glob) for glob in inputs)


def test_no_shell_file_no_step(repo: Repo) -> None:
    repo.write("a.py", "x = 1\n")
    assert ".config/blueprint/shell.just" not in render.parts(repo.root)
