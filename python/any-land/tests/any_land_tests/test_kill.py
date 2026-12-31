from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

from any_land import CommandChecks, Integrator
from any_land.testing import ME, make_world

if TYPE_CHECKING:
    from pathlib import Path

KILLER = b'enabled = true\nquick = ["sh", "-c", "if test -f ../../kill; then kill -9 $PPID; fi"]\nfull = ["true"]\n'

CHILD = """
import os, sys
from pathlib import Path
from git_porcelain import Identity
from any_land import CommandChecks, Integrator
root, source = Path(sys.argv[1]), Path(sys.argv[2])
Integrator(root, source, CommandChecks(env=dict(os.environ)), ambient=dict(os.environ),
           identity=Identity("Tester", "tester@example.invalid")).step(2000.0)
"""


def test_g8_a_kill_in_the_middle_of_a_round_loses_nothing_and_moves_nothing(tmp_path: Path) -> None:
    world = make_world(tmp_path, dict(os.environ), policy=KILLER)
    world.integrator.open_feature("F")
    before = world.tip("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    (tmp_path / "int" / "kill").write_text("x", encoding="utf-8")
    child = subprocess.run(
        [sys.executable, "-c", CHILD, str(tmp_path / "int"), str(tmp_path / "src")],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        check=False,
        capture_output=True,
    )
    assert child.returncode == -9, child.stderr.decode()
    again = Integrator(
        tmp_path / "int",
        tmp_path / "src",
        CommandChecks(env=dict(os.environ)),
        ambient=dict(os.environ),
        identity=ME,
    )
    assert again.status("F").tip == before
    assert again.status("F").queue == ("T1",)
    (tmp_path / "int" / "kill").unlink()
    again.step(3000.0)
    status = again.status("F")
    assert status.queue == ()
    assert status.merged == ("T1",)
    assert status.tip != before
