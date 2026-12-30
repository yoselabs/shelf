from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

from tools.consumer_replay import starter_trial


def test_release_starter_trial_installs_only_through_the_process_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def launch(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, '{"digest":"approved"}', "")

    monkeypatch.setattr(subprocess, "run", launch)
    starter_trial.run(tmp_path / "new", ("blueprint",), {})
    assert calls[0] == ["git", "init"]
    assert calls[1][:3] == ["uv", "init", "--package"]
    assert calls[2] == ["blueprint", "--json"]
    assert calls[3] == ["blueprint", "apply", "--approve", "approved"]
    assert calls[4] == ["uv", "run", "just", "check"]


def test_release_node_starter_trial_uses_one_apply_then_the_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    environments: list[object] = []

    def launch(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        environments.append(kwargs["env"])
        return subprocess.CompletedProcess(argv, 0, '{"digest":"approved"}', "")

    monkeypatch.setattr(subprocess, "run", launch)
    repo = tmp_path / "new-node"
    starter_trial.node(repo, ("blueprint",), {})
    assert calls == [
        ["git", "init"],
        ["npm", "init", "-y"],
        ["blueprint", "--json"],
        ["blueprint", "apply", "--approve", "approved"],
        ["just", "check"],
    ]
    assert all(environment == {"MISE_TRUSTED_CONFIG_PATHS": str(repo)} for environment in environments)
