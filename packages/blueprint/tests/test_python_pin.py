"""Python and uv version pins for python-uv repos: one pin, an honest range, a uv floor, images that read them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run, run_audit

if TYPE_CHECKING:
    from collections.abc import Iterator

    import pytest
    from blueprint.testing import Repo

_PYPROJECT = '[project]\nname = "x"\nrequires-python = ">=3.12"\n\n[tool.uv]\nrequired-version = ">=0.10"\n'
_MISE = '[tools]\nuv = "0.13.0"\n'


_PIN_ROWS = {f"stack.python-uv.{n}" for n in ("python-pin", "python-range", "uv-version", "uv-images")}


def _rows(repo: Repo) -> dict[str, tuple[Verdict, str]]:
    return {r.id: (r.verdict, r.evidence) for r in run(repo.root, concern="stack", env=repo.env).rows if r.id in _PIN_ROWS}


def _sound(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "")
    repo.write(".python-version", "3.12\n")
    repo.write("mise.toml", _MISE)


def _verdict(repo: Repo, row: str) -> Verdict:
    return _rows(repo)[f"stack.python-uv.{row}"][0]


def test_a_sound_setup_passes_every_pin_row(repo: Repo) -> None:
    _sound(repo)
    rows = _rows(repo)
    assert set(rows) == _PIN_ROWS
    assert {v for v, _ in rows.values()} == {Verdict.PASSING}


def test_no_pin_file_is_not_set_up(repo: Repo) -> None:
    _sound(repo)
    (repo.root / ".python-version").unlink()
    assert _verdict(repo, "python-pin") is Verdict.NOT_SET_UP


def test_a_patch_level_pin_passes(repo: Repo) -> None:
    _sound(repo)
    repo.write(".python-version", "3.12.7\n")
    assert _verdict(repo, "python-pin") is Verdict.PASSING


def test_a_pre_release_pin_passes(repo: Repo) -> None:
    _sound(repo)
    repo.write(".python-version", "3.15.0a1\n")
    assert _verdict(repo, "python-pin") is Verdict.PASSING


def test_a_range_in_the_pin_file_fails(repo: Repo) -> None:
    _sound(repo)
    repo.write(".python-version", ">=3.12\n")
    assert _verdict(repo, "python-pin") is Verdict.FAILING


def test_a_pin_below_the_range_fails(repo: Repo) -> None:
    _sound(repo)
    repo.write(".python-version", "3.11\n")
    assert _verdict(repo, "python-pin") is Verdict.FAILING


def test_a_workspace_member_requiring_a_newer_python_than_the_pin_fails(repo: Repo) -> None:
    _sound(repo)
    repo.write("pyproject.toml", _PYPROJECT + '\n[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("packages/a/pyproject.toml", '[project]\nname = "a"\nrequires-python = ">=3.13"\n')
    repo.write(".venv/lib/packages/b/pyproject.toml", '[project]\nname = "b"\nrequires-python = ">=3.14"\n')
    verdict, evidence = _rows(repo)["stack.python-uv.python-pin"]
    assert verdict is Verdict.FAILING
    assert "packages/a" in evidence
    assert ".venv" not in evidence


def test_the_member_manifests_are_not_found_by_a_glob_over_every_folder_including_the_venv(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `**` glob walked the whole checkout, the environment folder included, uncached, in every audit (gate-time.md)."""
    _sound(repo)
    globbed: list[str] = []
    real = Path.glob

    def spying(self: Path, pattern: str) -> Iterator[Path]:
        globbed.append(pattern)
        return real(self, pattern)

    monkeypatch.setattr(Path, "glob", spying)
    _rows(repo)
    assert "**/pyproject.toml" not in globbed


def test_a_capped_range_fails(repo: Repo) -> None:
    _sound(repo)
    repo.write("pyproject.toml", _PYPROJECT.replace('">=3.12"', '">=3.12,<3.14"'))
    assert _verdict(repo, "python-range") is Verdict.FAILING


def test_no_uv_floor_is_not_set_up(repo: Repo) -> None:
    _sound(repo)
    repo.write("pyproject.toml", '[project]\nname = "x"\nrequires-python = ">=3.12"\n')
    assert _verdict(repo, "uv-version") is Verdict.NOT_SET_UP


_TOOL_PYPROJECT = _PYPROJECT.replace('name = "x"', 'name = "mytool"') + '\n[project.scripts]\nmytool = "mytool:main"\n'
_LOCK = (
    'version = 1\n\n[[package]]\nname = "sqlite-sidecar"\nversion = "0.2.0"\n\n'
    '[[package]]\nname = "mytool"\nversion = "0.1.0"\nsource = { editable = "." }\n'
)
_TOOL_ROW = "stack.python-uv.uv-tool"


def _installed_tool(repo: Repo, versions: dict[str, str], *, installed: bool = True) -> None:
    """A uv whose `tool dir` holds an environment for mytool listing `versions` (name -> version)."""
    tools = repo.sysroot / "uv-tools"
    if installed:
        (tools / "mytool").mkdir(parents=True)
    listing = json.dumps([{"name": n, "version": v} for n, v in versions.items()])
    (repo.bin_dir / "uv").write_text(f"#!/bin/sh\nif [ \"$1\" = tool ]; then echo {tools}; exit 0; fi\ncat <<'EOF'\n{listing}\nEOF\n")
    (repo.bin_dir / "uv").chmod(0o755)


def _tool_row(repo: Repo) -> tuple[Verdict, str, str]:
    row = {r.id: r for r in run_audit(repo.root, concern="stack", env=repo.env).rows}[_TOOL_ROW]
    return row.verdict, row.evidence, row.remediation


def _application(repo: Repo, makefile: str = "check:\n\ttrue\n") -> None:
    repo.write("pyproject.toml", _TOOL_PYPROJECT)
    repo.write("uv.lock", _LOCK)
    repo.write("justfile", makefile)


def test_a_tool_env_older_than_the_lock_fails_and_names_the_repos_reinstall_step(repo: Repo) -> None:
    # src imported sqlite_sidecar.prepare (0.2.0) while the tool env kept 0.1.0; the daemon died on start.
    _application(repo, "check:\n\ttrue\ninstall:\n\tuv tool install --reinstall --editable .\n")
    _installed_tool(repo, {"sqlite-sidecar": "0.1.0", "mytool": "0.1.0"})
    verdict, evidence, remediation = _tool_row(repo)
    assert verdict is Verdict.FAILING
    assert "sqlite-sidecar 0.1.0 (lock 0.2.0)" in evidence
    assert "mytool 0.1.0" not in evidence  # the project itself is the lock's editable entry, not a dependency
    assert "just install" in remediation


def test_the_reinstall_step_is_a_justfile_recipe_when_the_gate_is_just(repo: Repo) -> None:
    repo.write("pyproject.toml", _TOOL_PYPROJECT)
    repo.write("uv.lock", _LOCK)
    repo.write("justfile", "check:\n    true\ninstall:\n    uv tool install --reinstall --editable .\n")
    _installed_tool(repo, {"sqlite-sidecar": "0.1.0"})
    assert "just install" in _tool_row(repo)[2]


def test_without_a_reinstall_step_the_remediation_asks_for_one_that_runs_after_a_lock_change(repo: Repo) -> None:
    _application(repo)
    _installed_tool(repo, {"sqlite-sidecar": "0.1.0"})
    remediation = _tool_row(repo)[2]
    assert "uv tool install --reinstall" in remediation
    assert "post-merge" in remediation


def test_a_tool_env_matching_the_lock_passes(repo: Repo) -> None:
    _application(repo)
    _installed_tool(repo, {"sqlite-sidecar": "0.2.0", "mytool": "0.1.0", "extra-only-in-env": "9.9"})
    assert _tool_row(repo)[0] is Verdict.PASSING


def test_a_tool_not_installed_on_this_machine_does_not_apply(repo: Repo) -> None:
    _application(repo)
    _installed_tool(repo, {}, installed=False)
    assert _tool_row(repo)[0] is Verdict.NOT_APPLICABLE


def test_the_tool_check_is_left_out_of_the_per_commit_run(repo: Repo) -> None:
    _application(repo)
    assert _TOOL_ROW not in {r.id for r in run(repo.root, concern="stack", env=repo.env).rows}


def _uv_images(repo: Repo) -> tuple[Verdict, str]:
    return _rows(repo)["stack.python-uv.uv-images"]


def test_an_image_copying_another_uv_fails(repo: Repo) -> None:
    _sound(repo)
    repo.write("Dockerfile", "FROM python:3.12-slim\nCOPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/\n")
    repo.write("tests/test.Dockerfile", "FROM python:3.12-slim\nCOPY --from=ghcr.io/astral-sh/uv:0.13.0@sha256:ab /uv /bin/\n")
    verdict, evidence = _uv_images(repo)
    assert verdict is Verdict.FAILING
    assert "Dockerfile" in evidence
    assert "latest" in evidence
    assert "test.Dockerfile" not in evidence


def test_no_uv_pin_with_an_image_copying_uv_is_not_set_up(repo: Repo) -> None:
    _sound(repo)
    (repo.root / "mise.toml").unlink()
    repo.write("Dockerfile", "FROM python:3.12-slim\nCOPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /bin/\n")
    assert _uv_images(repo)[0] is Verdict.NOT_SET_UP


def test_no_image_copying_uv_passes(repo: Repo) -> None:
    _sound(repo)
    assert _uv_images(repo)[0] is Verdict.PASSING


def test_an_image_copying_the_pinned_uv_passes(repo: Repo) -> None:
    _sound(repo)
    repo.write("Dockerfile", "FROM python:3.12-slim\nCOPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /bin/\n")
    assert _uv_images(repo)[0] is Verdict.PASSING


_INSTALLED = "stack.python-installed"


def _installed(repo: Repo, exit_code: int, out: str = "/x/python3.12") -> tuple[Verdict, str]:
    _sound(repo)
    (repo.bin_dir / "uv").write_text(f'#!/bin/sh\necho "{out}"\nexit {exit_code}\n')
    (repo.bin_dir / "uv").chmod(0o755)
    row = next(r for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == _INSTALLED)
    return row.verdict, row.evidence


def test_an_installed_pinned_python_passes_the_audit_probe(repo: Repo) -> None:
    verdict, evidence = _installed(repo, 0)
    assert verdict is Verdict.PASSING
    assert "3.12" in evidence


def test_a_missing_pinned_python_fails_and_says_how_to_install_it(repo: Repo) -> None:
    verdict, _ = _installed(repo, 2, "")
    assert verdict is Verdict.FAILING
    row = next(r for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == _INSTALLED)
    assert "uv python install 3.12" in row.remediation


def test_the_probe_is_audit_only(repo: Repo) -> None:
    _sound(repo)
    rows = {r.id for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert _INSTALLED not in rows


def test_no_pin_file_means_no_probe(repo: Repo) -> None:
    _sound(repo)
    (repo.root / ".python-version").unlink()
    rows = {r.id for r in run_audit(repo.root, concern="stack", env=repo.env).rows}
    assert _INSTALLED not in rows or _verdict_of(repo) is Verdict.NOT_APPLICABLE


def _verdict_of(repo: Repo) -> Verdict:
    return next(r.verdict for r in run_audit(repo.root, concern="stack", env=repo.env).rows if r.id == _INSTALLED)
