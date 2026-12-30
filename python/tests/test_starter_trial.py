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
