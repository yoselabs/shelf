from __future__ import annotations

import json
import sys
from pathlib import Path

from gate_runner_python._toml import table


def read_outcomes(path: str) -> dict[str, object] | None:
    try:
        return table(json.loads(Path(path).read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None


def say(line: str) -> None:
    sys.stderr.write(f"gate-runner: {line}\n")
    sys.stderr.flush()
