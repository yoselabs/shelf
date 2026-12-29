from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    monkeypatch.setenv("GATE_LEASE_ROOT", str(tmp_path / "leases"))
    monkeypatch.delenv("GATE_RUNNER_SERIAL", raising=False)

    def make(**tests: str) -> Path:
        (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    serial: runs alone\n    quarantine: flaky, cannot block\n")
        for name, body in tests.items():
            (tmp_path / f"test_{name}.py").write_text(textwrap.dedent(body))
        return tmp_path

    return make
