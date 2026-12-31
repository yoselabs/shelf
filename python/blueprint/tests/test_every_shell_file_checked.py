from __future__ import annotations

import shutil
import subprocess
import tomllib
from datetime import date
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.testing import run_cli

from blueprint import floor, gate_shell, render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_BAD = "#!/usr/bin/env bash\necho $1\n"


@pytest.mark.parametrize("path", ["deploy/tests/backup.bats", "deploy/tests/backup.sh", "deploy/backup_test.sh"])
def test_deploy_tests_are_linted_and_run_by_the_rendered_gate(repo: Repo, path: str) -> None:
    body = "@test 'backup' { false; }\n" if path.endswith(".bats") else "#!/bin/sh\nset -eu\nexit 1\n"
    repo.write(path, body)
    render.write(repo.root)
    assert '"shell-test"' in (repo.root / ".config/blueprint/base.just").read_text()
    repo.write_executable("../bin/uv", '#!/bin/sh\nexec "$@"\n')
    repo.write_executable("../bin/bats", "#!/bin/sh\nexit 1\n")
    failed = subprocess.run(["just", "shell-test"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False, timeout=30)
    assert failed.returncode != 0
    assert path in failed.stderr + failed.stdout
    repo.write(path, "@test 'backup' { true; }\n" if path.endswith(".bats") else "#!/bin/sh\nset -eu\nexit 0\n")
    repo.write_executable("../bin/bats", "#!/bin/sh\nexit 0\n")
    passed = subprocess.run(["just", "shell-test"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False, timeout=30)
    assert passed.returncode == 0, passed.stdout + passed.stderr
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == "stack.shell.tests")
    assert row.verdict is Verdict.PASSING


def test_a_repos_own_shell_test_recipe_is_not_redefined(repo: Repo) -> None:
    repo.write("deploy/tests/backup.sh", "#!/bin/sh\nexit 0\n")
    repo.write("justfile", "shell-test:\n    bats tests/shell\n")
    render.write(repo.root)
    rendered = "".join(part.read_text() for part in (repo.root / ".config/blueprint").iterdir() if part.is_file())
    assert "shell-test" not in rendered


@pytest.mark.parametrize(
    "path",
    [
        "tools/hooks/run.sh",
        ".hsh/run.sh",
        "tools/hooks/pre-commit",
        "deploy/tests/backup.bats",
        "deploy/tests/backup.sh",
        "deploy/backup_test.sh",
    ],
)
def test_shellcheck_reads_the_file(repo: Repo, capfd: pytest.CaptureFixture[str], path: str) -> None:
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck is not installed")
    repo.write("ok.sh", "#!/usr/bin/env bash\necho ok\n")
    assert gate_shell.shellcheck(repo.root, repo.env, whole=True) == 0
    repo.write(path, _BAD)
    assert gate_shell.shellcheck(repo.root, repo.env, whole=True) != 0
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


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_shellcheck_diagnostics_fail_even_with_exit_zero(repo: Repo, stream: str) -> None:
    repo.write("run.sh", _BAD)
    redirect = " >&2" if stream == "stderr" else ""
    repo.write_executable("../bin/shellcheck", f"#!/bin/sh\necho 'run.sh:2: warning: quote it [SC2086]'{redirect}\n")
    assert gate_shell.shellcheck(repo.root, repo.env, whole=True) != 0


def test_shellcheck_environment_cannot_hide_findings(repo: Repo) -> None:
    repo.write("run.sh", "#!/usr/bin/env bash\necho ok\n")
    env = {**repo.env, "SHELLCHECK_OPTS": "--severity=error --exclude=SC2086"}
    assert gate_shell.shellcheck(repo.root, env, whole=True) != 0


@pytest.mark.parametrize("path", [".shellcheckrc", "nested/.shellcheckrc", "shellcheckrc"])
@pytest.mark.parametrize("setting", ["severity=error", "source-path=/dev/null", "external-sources=false"])
def test_shellcheck_settings_cannot_weaken_the_floor(repo: Repo, path: str, setting: str) -> None:
    repo.write(path, setting + "\n")
    assert f"shellcheck.{setting.partition('=')[0]}" in "\n".join(floor.problems(repo.root, date(2026, 12, 25)))


def test_shellcheck_settings_can_add_checks(repo: Repo) -> None:
    repo.write(".shellcheckrc", "# full diagnostics\nseverity=style\nenable=all\nexternal-sources=true\n")
    assert floor.problems(repo.root, date(2026, 12, 25)) == []


@pytest.mark.parametrize("stack", ["python", "shell"])
def test_the_gate_step_refuses_shellcheck_rc_weakening(repo: Repo, stack: str) -> None:
    if stack == "python":
        for path, text in floor.rendered().items():
            repo.write(path, text)
        repo.write("app.py", "")
        repo.write(
            "pyproject.toml",
            '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n',
        )
    repo.write("run.sh", "#!/bin/sh\necho ok\n")
    repo.write(".shellcheckrc", "severity=error\n")
    result = run_cli(["gate", "preset", "--repo", str(repo.root)])
    assert result.returncode == 1
    assert "shellcheck.severity" in result.stderr
