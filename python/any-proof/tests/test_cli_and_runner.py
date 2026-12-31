from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from any_proof import SubprocessRunner
from any_proof.cli import main
from any_proof.testing import git

if TYPE_CHECKING:
    from pathlib import Path


def test_help_names_every_verb(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["--help"])
    assert stop.value.code == 0
    out = capsys.readouterr().out
    assert "capture" in out
    assert "status" in out


def test_the_runner_runs_without_a_shell_and_stops_a_hung_command(tmp_path: Path) -> None:
    runner = SubprocessRunner()
    done = runner.run([sys.executable, "-c", "import sys; print('a b'); sys.stderr.write('e')"], tmp_path, {}, 20)
    assert (done.exit, done.stdout.strip(), done.stderr) == (0, "a b", "e")
    hung = runner.run([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path, {}, 0.5)
    assert hung.timed_out
    assert runner.run(["no-such-binary-xyz"], tmp_path, {}, 5).exit is None


def test_capture_then_status_through_the_command_line(repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    script = tmp_path / "shot.py"
    script.write_text(
        "import os, sys\nfrom pathlib import Path\nPath(os.environ['EVIDENCE_OUT'], 'p.png').write_bytes(b'img')\nprint('p.png')\n"
    )
    points = tmp_path / "points.json"
    points.write_text(json.dumps([{"acceptance": "A1", "kind": "screenshot", "command": [sys.executable, str(script)]}]))
    common = ["--feature", "F1", "--tip", "HEAD", "--repo", str(repo), "--points", str(points), "--root", str(tmp_path / "ev")]
    assert main(["status", *common, "--scratch", str(tmp_path / "w")]) == 0
    assert json.loads(capsys.readouterr().out)["points"][0]["state"] == "unproven"
    assert main(["capture", *common, "--scratch", str(tmp_path / "w")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["points"][0]["state"] == "proven"
    assert out["tip"] == git(repo, "rev-parse", "HEAD")
    (repo / "docs.txt").write_text("x")
    git(repo, "commit", "-q", "-am", "move")
    assert main(["status", *common, "--scratch", str(tmp_path / "w")]) == 0
    assert json.loads(capsys.readouterr().out)["points"][0]["state"] == "stale"
    assert subprocess.run(["git", "-C", str(repo), "worktree", "list"], capture_output=True, text=True, check=True).stdout.count("\n") == 1
