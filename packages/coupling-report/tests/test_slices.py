"""The per-folder contract generator, carried over from task-loop's slice-contract test."""

from __future__ import annotations

from configparser import ConfigParser
from typing import TYPE_CHECKING

import pytest

from coupling_report import slice_contracts

if TYPE_CHECKING:
    from pathlib import Path

HEAD = "# kept prose\n[importlinter]\nroot_package = app\n"
PARENT = "importlinter:contract:slice-app.feature"
CHILD = "importlinter:contract:slice-app.feature.child"


def _project(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / "src/app" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _config(text: str) -> ConfigParser:
    config = ConfigParser(interpolation=None)
    config.read_string(text)
    return config


def _values(config: ConfigParser, section: str, key: str) -> set[str]:
    return set(config[section][key].split())


def test_nested_folders_protect_only_their_private_modules(tmp_path: Path) -> None:
    _project(
        tmp_path,
        {
            "__init__.py": "",
            "flat.py": "",
            "feature/__init__.py": "",
            "feature/api.py": "",
            "feature/private.py": "",
            "feature/child/__init__.py": "",
            "feature/child/api.py": "",
            "feature/child/private.py": "",
            "feature/static/style.css": "",
        },
    )
    text = slice_contracts(tmp_path, "app", HEAD)
    config = _config(text)
    assert _values(config, PARENT, "protected_modules") == {"app.feature.private"}
    assert _values(config, PARENT, "allowed_importers") == {"app.feature", "app.feature.api", "app.feature.private"}
    assert _values(config, CHILD, "protected_modules") == {"app.feature.child.private"}
    assert not any(name.endswith("slice-app") or "static" in name for name in config.sections())
    for name in (PARENT, CHILD):
        assert config[name]["type"] == "protected"
        assert config[name]["as_packages"] == "False"
        assert config[name]["unmatched_ignore_imports_alerting"] == "error"
    assert slice_contracts(tmp_path, "app", text) == text
    assert text.startswith(HEAD)


def test_generation_keeps_reviewed_exceptions_and_never_invents_one(tmp_path: Path) -> None:
    _project(tmp_path, {"feature/private.py": "", "outsider.py": "from .feature import private"})
    text = slice_contracts(tmp_path, "app", HEAD)
    assert all("ignore_imports" not in section for section in _config(text).values())
    approved = text.replace(
        "unmatched_ignore_imports_alerting = error",
        "unmatched_ignore_imports_alerting = error\nignore_imports =\n    app.outsider -> app.feature.private",
    )
    assert slice_contracts(tmp_path, "app", approved) == approved


@pytest.mark.parametrize("added", ["shelf_request.py", "feature/__init__.py", "feature/new.py", "feature/child/private.py"])
def test_a_new_module_inside_a_folder_changes_the_generated_text(tmp_path: Path, added: str) -> None:
    _project(tmp_path, {"__init__.py": "", "feature/private.py": ""})
    text = slice_contracts(tmp_path, "app", HEAD)
    _project(tmp_path, {added: ""})
    changed = slice_contracts(tmp_path, "app", text) != text
    assert changed is (added != "shelf_request.py")


def test_a_folder_without_a_door_still_has_private_modules(tmp_path: Path) -> None:
    _project(tmp_path, {"feature/private.py": ""})
    assert _values(_config(slice_contracts(tmp_path, "app", HEAD)), PARENT, "protected_modules") == {"app.feature.private"}


def test_a_folder_deeper_than_the_limit_needs_a_layout_decision(tmp_path: Path) -> None:
    _project(tmp_path, {"one/two/three/private.py": ""})
    with pytest.raises(ValueError, match="2 folder levels"):
        slice_contracts(tmp_path, "app", HEAD)
    assert slice_contracts(tmp_path, "app", HEAD, max_depth=3)
