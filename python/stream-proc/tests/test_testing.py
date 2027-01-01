from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from stream_proc.testing import popen_from_run

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_adapting_a_command_preserves_its_result_without_loading_python_startup_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = tmp_path / "python-started"
    (tmp_path / "sitecustomize.py").write_text(f"from pathlib import Path\nPath({str(started)!r}).touch()\n")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    calls: list[tuple[list[str], dict[str, object]]] = []

    def run(args: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        calls.append((args, options))
        return subprocess.CompletedProcess(args, 7, "output", "diagnostic")

    with popen_from_run(run)(["a-tool", "an argument"], start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        assert child.communicate(input=b"request", timeout=10) == (b"output", b"diagnostic")
        assert child.returncode == 7
    assert calls == [(["a-tool", "an argument"], {"capture_output": True, "check": False, "timeout": 10, "input": b"request"})]
    assert not started.exists()
