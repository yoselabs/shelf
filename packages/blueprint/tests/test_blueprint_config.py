"""Blueprint's config is typed: a key no parse function of `blueprint.config` takes fails the audit, never is ignored (shelf-m9xf.3)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import config

if TYPE_CHECKING:
    from pathlib import Path

STATE = """[profile]
kind = "library"
stacks = ["python-uv"]

[settings]
clean-clone-seconds = 240

[[override]]
id = "gate.x"
reason = "r"
expires = 2027-01-01
decided_by = "owner"

[agents]
layer_config = "src/"
"""
PYPROJECT = """[project]
name = "x"

[tool.blueprint.gate]
spell-paths = ["src"]
steps = ["arch"]

[[tool.blueprint.gate.generated]]
name = "schema"
command = "x {out}"
outputs = ["schema"]

[tool.blueprint.test]
floor = 80

[tool.blueprint.test.units.core]
paths = ["tests/core"]

[tool.blueprint.verify]
pure-core = ["x.core"]

[[tool.blueprint.waivers]]
id = "gate.y"
reason = "r"
since = 2026-12-01
until = 2027-01-01
"""


def _repo(root: Path, state: str = STATE, pyproject: str = PYPROJECT) -> Path:
    (root / ".config").mkdir()
    (root / ".config/blueprint.toml").write_text(state)
    (root / "pyproject.toml").write_text(pyproject)
    return root


def test_a_config_using_only_known_keys_has_no_problem(tmp_path: Path) -> None:
    assert config.problems(_repo(tmp_path)) == []


@pytest.mark.parametrize(
    ("state", "pyproject", "named"),
    [
        ("totally_unknown = 1\n" + STATE, PYPROJECT, ".config/blueprint.toml: `totally_unknown`"),
        (STATE.replace('kind = "library"', 'kind = "library"\nnonsense = 3'), PYPROJECT, ".config/blueprint.toml: `profile.nonsense`"),
        (STATE + "not_a_setting = 2\n", PYPROJECT, ".config/blueprint.toml: `agents.not_a_setting`"),
        (STATE.replace("[settings]\n", "[settings]\nnot_a_setting = 2\n"), PYPROJECT, ".config/blueprint.toml: `settings.not_a_setting`"),
        (STATE.replace('decided_by = "owner"', 'decided_by = "owner"\nwhy = "x"'), PYPROJECT, ".config/blueprint.toml: `override[1].why`"),
        (STATE, PYPROJECT.replace("spell-paths", "spell-path"), "pyproject.toml: `tool.blueprint.gate.spell-path`"),
        (STATE, PYPROJECT + "[tool.blueprint.bogus]\nx = 1\n", "pyproject.toml: `tool.blueprint.bogus`"),
        (
            STATE,
            PYPROJECT.replace('paths = ["tests/core"]', 'path = ["tests/core"]'),
            "pyproject.toml: `tool.blueprint.test.units.core.path`",
        ),
        (STATE, PYPROJECT.replace("outputs = ", "output = "), "pyproject.toml: `tool.blueprint.gate.generated[1].output`"),
    ],
)
def test_an_unknown_nested_key_is_named(tmp_path: Path, state: str, pyproject: str, named: str) -> None:
    found = config.problems(_repo(tmp_path, state, pyproject))
    assert len(found) == 1
    assert found[0].startswith(named)
    assert "not in blueprint's schema" in found[0]
    assert "newer than this blueprint" in found[0]


def test_an_agents_value_no_template_uses_is_named(tmp_path: Path) -> None:
    found = config.problems(_repo(tmp_path, STATE.replace('layer_config = "src/"', 'layer_config = "src/"\ncroe = "typo"')))
    assert [p for p in found if p.startswith(".config/blueprint.toml: `agents.croe`")]


def test_the_audit_fails_on_an_unknown_key(tmp_path: Path) -> None:
    from blueprint.runner import run  # noqa: PLC0415 -- the whole audit, only here

    root = _repo(tmp_path, "totally_unknown = 1\n" + STATE)
    assert [p for p in run(root).problems if "`totally_unknown`" in p]


def test_the_typed_tables_hold_the_values_the_readers_use(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    tool, _ = config.tool(root)
    assert tool.gate.spell_paths == ("src",)
    assert tool.gate.steps == ("arch",)
    assert [g.name for g in tool.gate.generated] == ["schema"]
    assert tool.test.floor == 80
    assert tool.test.units["core"].paths == ("tests/core",)
    assert tool.verify.pure_core == ("x.core",)


def test_profile_packages_no_longer_read_is_named(tmp_path: Path) -> None:
    found = config.problems(_repo(tmp_path, STATE.replace('kind = "library"', 'kind = "library"\npackages = ["x"]')))
    assert [p for p in found if p.startswith(".config/blueprint.toml: `profile.packages`")]


def test_tool_blueprint_is_read_from_the_python_folder(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend/pyproject.toml").write_text(PYPROJECT)
    assert config.tool(tmp_path)[0].test.units["core"].paths == ("tests/core",)
    assert config.tool(tmp_path)[0].waivers[0].id == "gate.y"


def test_an_override_expires_given_as_a_quoted_iso_date_counts_as_a_date(tmp_path: Path) -> None:
    """2026-12-15: `expires = "2027-01-31"` (quoted) was reported as 'needs an expires date', which says nothing about the quotes."""
    from datetime import date  # noqa: PLC0415 -- only here

    from blueprint.profile import load_state  # noqa: PLC0415

    quoted = STATE.replace("expires = 2027-01-01", 'expires = "2027-01-31"')
    state = load_state(_repo(tmp_path, quoted), today=date(2026, 12, 1))
    assert not [p for p in state.problems if "expires" in p]
