from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

_TOOLS = ("bd", "just", "prek", "git", "uv")
_SYSTEM = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin")


def _real(tool: str) -> Path | None:
    found = shutil.which(tool)
    if found is None:
        return None
    if Path(found).resolve().name == "mise" and shutil.which("mise"):
        done = subprocess.run(["mise", "which", tool], capture_output=True, text=True, check=False)
        return Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None
    return Path(found)


def hermetic_path() -> str:
    dirs = [str(Path(sys.executable).parent)]
    dirs += [str(p.parent) for t in _TOOLS if (p := _real(t)) is not None]
    dirs += list(_SYSTEM)
    return ":".join(dict.fromkeys(dirs))


def has(tool: str) -> bool:
    return _real(tool) is not None
