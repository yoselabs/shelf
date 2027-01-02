from __future__ import annotations

import json
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint.stacks.node.tools import floor_biome

from blueprint import floor_pins

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("2.6.8", floor_biome.VERSION),
        ("^2.6.11", floor_biome.VERSION),
        ("2.6.12", "2.6.12"),
        ("^2.6.12", "^2.6.12"),
        ("~2.7.0", "~2.7.0"),
        ("3.0.0", floor_biome.VERSION),
        ("2.7.0-beta.1", floor_biome.VERSION),
        (">=2.6.12", floor_biome.VERSION),
    ],
)
def test_adoption_keeps_newer_supported_biome_dependencies(repo: Repo, version: str, expected: str) -> None:
    repo.write("package.json", json.dumps({"devDependencies": {floor_biome.PACKAGE: version}}))
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    assert floor_pins.write(repo.root, repo.env).error == ""
    manifest = json.loads((repo.root / "package.json").read_text())
    assert manifest["devDependencies"][floor_biome.PACKAGE] == expected


@pytest.mark.parametrize(
    ("key", "version"),
    [
        ("github:biomejs/biome", "2.6.12"),
        ("conftest", "0.72.0"),
        ("npm:typescript", "5.9.4"),
        ("github:gastownhall/beads", "1.4.0"),
        ("prek", "0.6.0"),
    ],
)
def test_adoption_keeps_existing_newer_mise_tools(repo: Repo, key: str, version: str) -> None:
    repo.write(".config/mise.toml", f'[tools]\n"{key}" = "{version}"\n')
    repo.fake_tool(repo.bin_dir / "mise", "[]")
    assert floor_pins.write(repo.root, repo.env).error == ""
    assert tomllib.loads((repo.root / ".config/mise.toml").read_text())["tools"][key] == version


@pytest.mark.parametrize("section", floor_biome.DEPENDENCIES)
def test_biome_repins_only_its_own_dependency(repo: Repo, section: str) -> None:
    repo.write("package.json", json.dumps({section: {floor_biome.PACKAGE: "2.6.8", "other": "2.6.8"}}))
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    assert floor_pins.write(repo.root, repo.env).error == ""
    manifest = json.loads((repo.root / "package.json").read_text())
    assert manifest[section] == {floor_biome.PACKAGE: floor_biome.VERSION, "other": "2.6.8"}


@pytest.mark.parametrize("pin_file", floor_biome.PINS)
@pytest.mark.parametrize("version", ["2.6.8", "2.6.12", "3.0.0", "^2.6.12"])
def test_mise_table_pins_follow_the_same_floor(repo: Repo, version: str, pin_file: str) -> None:
    repo.write(pin_file, f'[tools."github:biomejs/biome"]\nversion = "{version}"\nbin = "biome"\n')
    repo.fake_tool(repo.bin_dir / "mise", "")
    assert floor_pins.write(repo.root, repo.env).error == ""
    tools = tomllib.loads((repo.root / pin_file).read_text())["tools"]
    expected = "2.6.12" if version == "2.6.12" else floor_biome.VERSION
    assert tools["github:biomejs/biome"] == {"version": expected, "bin": "biome"}


def test_compose_adoption_keeps_a_newer_conftest_pin(repo: Repo) -> None:
    repo.write("compose.yml", "services: {}\n")
    before = '[tools]\nconftest = "0.72.0"\n'
    repo.write(".config/mise.toml", before)
    assert floor_pins.write_compose(repo.root, repo.env).written == ()
    assert (repo.root / ".config/mise.toml").read_text() == before
