from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from any_proc.testing import runnable_tool
from blueprint.concerns.node import starter
from blueprint.design_rules import node_design
from blueprint.parts_folder import FOLDER
from blueprint.stacks.node.tools import floor_biome


def test_generated_service_passes_design_rules_and_biome(tmp_path: Path) -> None:
    files = starter.files(tmp_path, {"package.json": '{"name":"hello-world"}'})
    assert json.loads(files["package.json"])["devDependencies"]["@biomejs/biome"] == floor_biome.VERSION
    assert "src/greetings/repository.ts" not in files
    assert "Hello, ${name}!" in files["src/greetings/service.ts"]
    assert "repository" not in files["src/greetings/routes.ts"]
    rules = files[".dependency-cruiser.cjs"]
    assert "routes-only-use-service" in rules
    assert "service-is-framework-free" in rules
    for name, text in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    floor = tmp_path / FOLDER / "biome.base.json"
    floor.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(node_design.__file__).parent.parent / "stacks" / "node" / "floor" / "biome.base.json", floor)
    installed = tmp_path / ".config/checks/.venv/lib/tool/package.json"
    installed.parent.mkdir(parents=True)
    installed.write_text('{"generated":true}', encoding="utf-8")
    assert node_design.scan(tmp_path, list(files), list(files)) == {}
    biome = runnable_tool("biome")
    assert biome is not None, "the pinned Biome tool must be installed"
    checked = subprocess.run([biome, "ci", "."], cwd=tmp_path, capture_output=True, text=True, check=False, timeout=30)
    assert checked.returncode == 0, checked.stdout + checked.stderr
