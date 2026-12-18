"""An untrusted mise config: one actionable line naming `mise trust`, never raw mise errors, never trusted for the owner."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import mise_trust
from blueprint.testing import run_cli

if TYPE_CHECKING:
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
