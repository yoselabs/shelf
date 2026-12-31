from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from gate_runner_python.run_plan import package_names, prepare, shared
from gate_runner_python.select import selection

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("changed", "expected"),
    [
        (None, ["app", "base", "leaf"]),
        ([], []),
        (["pyproject.toml"], ["app", "base"]),
        (["unknown.py"], ["app", "base", "leaf"]),
        (["base/src/base.py"], ["app", "base"]),
        (["base/tests/test_case.py"], ["app", "base"]),
        (["leaf/src/leaf.py"], ["leaf"]),
        (["uv.lock"], ["app", "base"]),
    ],
)
def test_package_selection_is_the_full_plans_selection_without_exports(
    tmp_path: Path, changed: list[str] | None, expected: list[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["base", "app", "leaf"]\n')
    for name, deps in (("base", "[]"), ("app", '["base"]'), ("leaf", "[]")):
        folder = tmp_path / name
        (folder / "tests").mkdir(parents=True)
        (folder / "pyproject.toml").write_text(f'[project]\nname = "{name}"\ndependencies = {deps}\n')
    (tmp_path / "app/tests/test_reader.py").write_text("from base.tests.test_case import value\n")
    (tmp_path / "base/tests/test_case.py").write_text("value = 1\n")
    calls: list[list[str]] = []

    def export(_repo: Path, names: list[str]) -> dict[str, str]:
        calls.append(names)
        return dict.fromkeys(names, "resolved")

    selected = prepare(tmp_path, lambda: changed, lambda: {"base"})
    paths, names = selection(tmp_path, changed, lambda: {"base"}, selected.rules)
    assert selected.packages == sorted(names)
    assert selected.packages == expected
    assert selected.paths == paths
    assert calls == []
    cache = tmp_path / "cache"
    assert package_names(tmp_path, cache, lambda: selected.packages) == selected.packages
    assert not list(cache.rglob("plan"))
    assert calls == []
    full = shared(tmp_path, cache, lambda: selected.complete(tmp_path, {}, exporter=export))
    assert full.packages == selected.packages
    assert [path for path, _ in full.suites] == selected.paths
    assert len(calls) == bool(selected.paths)
    assert package_names(tmp_path, cache, lambda: ["wrong"]) == full.packages
    assert shared(tmp_path, cache, lambda: selected.complete(tmp_path, {}, exporter=export)) == full
    assert len(calls) == bool(selected.paths)
