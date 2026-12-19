"""An untrusted mise config: one actionable line naming `mise trust`, never raw mise errors, never trusted for the owner."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from blueprint import mise_trust, model
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.testing import Repo


def _untrusted(repo: Repo) -> str:
    config = repo.root / ".config" / "mise.toml"
    repo.write(".config/mise.toml", "[tools]\n")
    repo.fake_tool(repo.bin_dir / "mise", f"{config}: untrusted")
    return str(config)


def test_an_untrusted_config_gets_one_line_naming_mise_trust(repo: Repo) -> None:
    config = _untrusted(repo)
    line = mise_trust.diagnosis(repo.root, repo.env)
    assert line is not None
    assert "\n" not in line
    assert f"mise trust --yes {config}" in line


def test_a_trusted_config_or_none_gets_no_line(repo: Repo) -> None:
    assert mise_trust.diagnosis(repo.root, repo.env) is None
    repo.write(".config/mise.toml", "[tools]\n")
    repo.fake_tool(repo.bin_dir / "mise", f"{repo.root}/.config/mise.toml: trusted")
    assert mise_trust.diagnosis(repo.root, repo.env) is None


@pytest.mark.parametrize("argv", [["gate", "render"], ["gate", "render", "--check"]])
def test_gate_render_stops_with_the_line_and_writes_nothing(repo: Repo, monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    config = _untrusted(repo)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    done = run_cli([*argv, "--repo", str(repo.root)])
    assert done.returncode == mise_trust.EXIT
    assert done.stderr.count("\n") == 1
    assert f"mise trust --yes {config}" in done.stderr
    assert done.stdout == ""


def test_apply_stops_with_the_line_before_changing_anything(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _untrusted(repo)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    done = run_cli(["apply", "--repo", str(repo.root), "--approve", "000000000000"], cwd=repo.root)
    assert done.returncode == mise_trust.EXIT
    assert "mise trust --yes" in done.stderr


def test_the_diagnosis_lists_the_tree_once_not_once_per_detection_question(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    """Profile detection asks the tree dozens of questions; each one walking the repo cost the gate step ~29 listings (gate-time.md)."""
    repo.write(".config/mise.toml", "[tools]\n")
    repo.write("Dockerfile", "FROM scratch\n")
    repo.write("scripts/run.sh", "echo\n")
    repo.fake_tool(repo.bin_dir / "mise", f"{repo.root}/.config/mise.toml: trusted")
    listed = 0
    real = os.walk

    def counting(top: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        nonlocal listed
        listed += top == repo.root
        return real(top)

    monkeypatch.setattr(model.os, "walk", counting)
    assert mise_trust.diagnosis(repo.root, repo.env) is None
    assert listed == 1


@pytest.mark.parametrize("argv", [[], ["--json"], ["--audit"]])
def test_bare_blueprint_stops_with_the_line_before_any_mise_shim_call(repo: Repo, monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    """shelf-nbmm.160: bare `blueprint` in an untrusted clone printed raw mise errors; the diagnosis ran only in `apply`."""
    config = _untrusted(repo)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    done = run_cli([*argv, "--repo", str(repo.root)], cwd=repo.root)
    assert done.returncode == mise_trust.EXIT
    assert f"mise trust --yes {config}" in done.stderr
    assert done.stdout == ""
    assert "not trusted" not in done.stderr


def test_relay_stops_with_the_line_too(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    config = _untrusted(repo)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    done = run_cli(["relay", "--repo", str(repo.root)], cwd=repo.root)
    assert done.returncode == mise_trust.EXIT
    assert f"mise trust --yes {config}" in done.stderr


def test_a_folder_listed_by_mise_is_named_by_its_config_file(repo: Repo) -> None:
    """shelf-nbmm.166: `mise trust --show` lists the folder; `mise trust --yes <folder>` is not the config file the owner reads."""
    repo.write(".config/mise.toml", "[tools]\n")
    repo.fake_tool(repo.bin_dir / "mise", f"{repo.root}: untrusted")
    line = mise_trust.diagnosis(repo.root, repo.env)
    assert line is not None
    assert line.endswith(f"mise trust --yes {repo.root}/.config/mise.toml")
