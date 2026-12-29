from __future__ import annotations

import contextlib
import importlib
import io
import sys
import warnings
from collections import abc
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import coverage
import pytest
from py_symbols import functions, innermost

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

_PYTEST_ARGS = ("-q", "-p", "no:cacheprovider", "-o", "addopts=", "--import-mode=importlib")


@dataclass(frozen=True)
class Reach:
    files: frozenset[str]
    functions: frozenset[tuple[str, str]]
    passed: bool


@dataclass(eq=False)
class _PerTest:
    root: Path
    wanted: frozenset[str]
    lines: dict[str, dict[str, set[int]]] = field(default_factory=dict)
    passed: dict[str, bool] = field(default_factory=dict)

    def pytest_collection_modifyitems(self, items: list[pytest.Item], config: pytest.Config) -> None:
        chosen = [item for item in items if item.nodeid in self.wanted]
        config.hook.pytest_deselected(items=[item for item in items if item.nodeid not in self.wanted])
        items[:] = chosen

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Generator[None, object, object]:
        measure = coverage.Coverage(data_file=None, config_file=False, include=[f"{self.root}/*"])
        measure.start()
        try:
            return (yield)
        finally:
            measure.stop()
            data = measure.get_data()
            self.lines[item.nodeid] = {name: set(data.lines(name) or ()) for name in data.measured_files()}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "call" or not report.passed:
            self.passed[report.nodeid] = self.passed.get(report.nodeid, True) and report.passed


def _hit(path: Path, lines: set[int]) -> set[str]:
    spans = functions(path.read_text(encoding="utf-8"))
    return {name for line in lines if (name := innermost(spans, line)) is not None}


def _function_names(path: Path) -> frozenset[str]:
    return frozenset(span.name for span in functions(path.read_text(encoding="utf-8")))


@contextlib.contextmanager
def _importable(root: Path, folders: Iterable[str]) -> Generator[None]:
    added = [str(root / folder) for folder in folders]
    sys.path[:0] = added

    def purge() -> None:
        for name, module in list(sys.modules.items()):
            origin = getattr(module, "__file__", None)
            path = getattr(module, "__path__", ())
            locations: Iterable[str] = path if isinstance(path, abc.Iterable) else ()
            if (isinstance(origin, str) and Path(origin).is_relative_to(root)) or any(
                Path(path).is_relative_to(root) for path in locations
            ):
                del sys.modules[name]

    importlib.invalidate_caches()
    purge()
    try:
        yield
    finally:
        purge()
        for entry in added:
            sys.path.remove(entry)


def run(
    root: Path,
    node_ids: Iterable[str],
    *,
    import_roots: Iterable[str] = ("src",),
    exclude: Iterable[str] = ("tests/",),
) -> dict[str, Reach]:
    root = root.resolve()
    wanted = sorted(set(node_ids))
    if not wanted:
        return {}
    plugin = _PerTest(root, frozenset(wanted))
    files = sorted({test.split("::")[0] for test in wanted if (root / test.split("::")[0]).is_file()})
    if files:
        with _importable(root, import_roots), contextlib.redirect_stdout(io.StringIO()), warnings.catch_warnings():
            warnings.resetwarnings()
            pytest.main([*_PYTEST_ARGS, "--rootdir", str(root), *(str(root / name) for name in files)], plugins=[plugin])
    skipped = tuple(exclude)
    results: dict[str, Reach] = {}
    for test in wanted:
        executed = {
            name: lines
            for name, lines in plugin.lines.get(test, {}).items()
            if lines and Path(name).is_relative_to(root) and not Path(name).relative_to(root).as_posix().startswith(skipped)
        }
        hit = {
            (Path(name).relative_to(root).as_posix(), function) for name, lines in executed.items() for function in _hit(Path(name), lines)
        }
        files_hit = frozenset(Path(name).relative_to(root).as_posix() for name in executed)
        results[test] = Reach(files_hit, frozenset(hit), plugin.passed.get(test, False))
    return results


def union(reaches: Iterable[Reach]) -> Reach:
    items = list(reaches)
    return Reach(
        frozenset().union(*(item.files for item in items)),
        frozenset().union(*(item.functions for item in items)),
        bool(items) and all(item.passed for item in items),
    )
