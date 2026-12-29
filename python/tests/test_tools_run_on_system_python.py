import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("script", ["consumer_replay/consumer_replay.py", "consumer_smoke/consumer_smoke.py", "corpus_diff/corpus_diff.py"])
def test_the_script_starts_without_installed_packages(script: str) -> None:
    done = subprocess.run(
        [sys.executable, "-I", "-S", str(_ROOT / "tools" / script), "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
