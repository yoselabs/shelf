from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.stacks import profile_data
from blueprint.toml_shape import Shape, TomlShapeError, walk

from blueprint import plugins

if TYPE_CHECKING:
    from pathlib import Path

_DECLARED: dict[str, Shape] = {"plugin": plugins.PLUGIN, "profile": profile_data.PROFILE}
_CASES: list[tuple[str, str, object]] = [
    ("plugin", "default", {"default": 1}),
    ("plugin", "modules", {"modules": 1}),
    ("plugin", "modules[0]", {"modules": [1]}),
    ("plugin", "snippet", {"snippet": 1}),
    ("plugin", "snippet[0]", {"snippet": [1]}),
    ("plugin", "snippet[0].frameworks", {"snippet": [{"frameworks": 1}]}),
    ("plugin", "snippet[0].frameworks[0]", {"snippet": [{"frameworks": [1]}]}),
    ("profile", "pins", {"pins": 1}),
    ("profile", "pins.k", {"pins": {"k": 1}}),
    ("profile", "role", {"role": 1}),
    ("profile", "role[0]", {"role": [1]}),
    ("profile", "role[0].na", {"role": [{"na": 1}]}),
]


@pytest.mark.parametrize(("name", "path", "document"), _CASES, ids=[f"{n}:{p}={d}" for n, p, d in _CASES])
def test_a_wrong_type_at_any_declared_key_is_refused_at_its_path(name: str, path: str, document: object) -> None:
    with pytest.raises(TomlShapeError) as refused:
        walk(_DECLARED[name], document, f"{name}.toml", "")
    assert refused.value.path == path


def test_every_shipped_manifest_and_profile_holds_its_shape() -> None:
    assert plugins.load_plugins(plugins.PLUGIN_DIR)
    assert profile_data.load_profiles(profile_data.PROFILE_DIR)


@pytest.mark.parametrize("line", ["modules = 1"])
def test_a_plugin_manifest_of_the_wrong_type_is_refused_by_the_loader(tmp_path: Path, line: str) -> None:
    base = 'id = "p"\ntitle = "t"\ndefault = "on"\nrows = ["a"]\n'
    key = line.split(" ", maxsplit=1)[0]
    (tmp_path / "p.toml").write_text("\n".join(row for row in [*base.splitlines(), line] if not row.startswith(f"{key} =") or row == line))
    with pytest.raises(TomlShapeError, match=key):
        plugins.load_plugins(tmp_path)


@pytest.mark.parametrize("body", ["pins = 1"])
def test_a_profile_of_the_wrong_type_is_refused_by_the_loader(tmp_path: Path, body: str) -> None:
    (tmp_path / "s.toml").write_text(f'stack = "s"\n{body}\n')
    with pytest.raises(TomlShapeError):
        profile_data.load_profiles(tmp_path)
