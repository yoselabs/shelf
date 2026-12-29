from __future__ import annotations

from pathlib import Path

from gate_runner_python.graph import package_path

from blueprint import preset

ROOT = Path(__file__).resolve().parent.parent


def test_the_packaged_preset_matches_the_shelfs_own_config() -> None:
    packaged = (package_path(ROOT, "blueprint") / "src" / "blueprint" / "preset.toml").read_text()
    assert packaged == preset.render(preset.snapshot(ROOT)), (
        "run `uv run python tools/preset_refresh/preset_refresh.py` and commit preset.toml"
    )
