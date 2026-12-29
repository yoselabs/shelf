from __future__ import annotations

import tomllib
from pathlib import Path

from gate_runner_python.graph import member_paths

_ROOT = Path(__file__).resolve().parent.parent

_MIN_PACKAGES_WITH_TESTS = 20


def _declared_testpaths() -> set[str]:
    cfg = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return set(cfg["tool"]["pytest"]["ini_options"]["testpaths"])


def _package_test_dirs(root: Path = _ROOT) -> set[str]:
    return {f"{directory}/tests" for directory in member_paths(root).values() if any((root / f"{directory}/tests").rglob("*.py"))}


def test_the_walk_found_the_packages() -> None:
    found = _package_test_dirs()
    assert len(found) >= _MIN_PACKAGES_WITH_TESTS, f"only {len(found)} package test dirs found — is the walk pointed at the right tree?"


def test_a_folder_a_deleted_package_left_behind_is_no_suite(tmp_path: Path) -> None:
    packages = tmp_path / "packages"
    cache, kept = packages / "gone/tests/__pycache__", packages / "kept/tests"
    cache.mkdir(parents=True)
    (cache / "test_x.cpython-312.pyc").write_bytes(b"")
    kept.mkdir(parents=True)
    (kept / "test_x.py").write_text("", encoding="utf-8")
    (kept.parent / "pyproject.toml").write_text('[project]\nname="kept"\n')
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers=["packages/*"]\n')
    assert _package_test_dirs(tmp_path) == {"packages/kept/tests"}


def test_every_package_suite_is_in_the_gate() -> None:
    missing = sorted(_package_test_dirs() - _declared_testpaths())
    assert missing == [], (
        "these package test suites exist on disk but are NOT in `testpaths`, so "
        f"`just check` never runs them: {missing}. Add them to the root pyproject.toml."
    )


def test_the_gate_lists_no_path_that_does_not_exist() -> None:
    stale = sorted(p for p in _declared_testpaths() if not (_ROOT / p).is_dir())
    assert stale == [], f"`testpaths` names directories that do not exist: {stale}"
