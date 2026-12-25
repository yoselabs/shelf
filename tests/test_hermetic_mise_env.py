"""A test run cannot install a tool with the developer's mise, nor rewrite the developer's shims (2026-12-25).

A probe of an uninstalled pin in a throwaway repo made mise download it, then rewrite every shim to the first `mise` on PATH: the
test's fake. Every command through a shim then exited 0 and did nothing.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SWITCHES = ("MISE_AUTO_INSTALL", "MISE_EXEC_AUTO_INSTALL", "MISE_NOT_FOUND_AUTO_INSTALL")

# Runs the root conftest the way pytest imports it, then reads what a child of a test would inherit.
_PROBE = """
import json, os, runpy
runpy.run_path("conftest.py")
print(json.dumps({k: v for k, v in os.environ.items() if k.startswith("MISE_")}))
"""


def test_a_test_run_installs_nothing_and_writes_shims_of_its_own(tmp_path: Path) -> None:
    real = tmp_path / "home" / "shims"
    env = {**os.environ, **dict.fromkeys(_SWITCHES, "true"), "MISE_OFFLINE": "0", "MISE_SHIMS_DIR": str(real)}
    ran = subprocess.run([sys.executable, "-I", "-c", _PROBE], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    got = json.loads(ran.stdout)
    assert {name: got[name] for name in _SWITCHES} == dict.fromkeys(_SWITCHES, "false")
    assert got["MISE_OFFLINE"] == "1"
    assert Path(got["MISE_SHIMS_DIR"]) != real
