from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from any_proc.testing import runnable_tool
from blueprint.concerns.node import starter
from blueprint.design_rules import node_design
from blueprint.parts_folder import FOLDER


def test_generated_service_passes_design_rules_and_biome(tmp_path: Path) -> None:
    files = starter.files(tmp_path, {"package.json": '{"name":"hello-world"}'})
    for name, text in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    floor = tmp_path / FOLDER / "biome.base.json"
    floor.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(node_design.__file__).parent.parent / "floor" / "biome.base.json", floor)
    assert node_design.scan(tmp_path, list(files), list(files)) == {}
    biome = runnable_tool("biome")
    assert biome is not None, "the pinned Biome tool must be installed"
    checked = subprocess.run([biome, "ci", "."], cwd=tmp_path, capture_output=True, text=True, check=False, timeout=30)
    assert checked.returncode == 0, checked.stdout + checked.stderr
