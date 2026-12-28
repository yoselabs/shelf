import re
import tomllib
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import TypedDict

import pytest
from gate_runner_python.graph import member_paths

from tools.arch_rules import arch_rules
from tools.scan_rules import arch_tests

_ROOT = Path(__file__).resolve().parent.parent


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name.strip().lower())


def _src_import_names(root: Path) -> set[str]:
    return {
        p.name
        for directory in member_paths(root).values()
        for p in (root / directory / "src").glob("*")
        if p.is_dir() and p.name.isidentifier()
    }


class _Contract(TypedDict, total=False):
    name: str
    type: str
    source_modules: list[str]
    modules: list[str]
    packages_with_private_modules: list[str]
    ancestors: list[str]
    ignore_imports: list[str]


class _ImportLinter(TypedDict):
    root_packages: list[str]
    contracts: list[_Contract]


def _importlinter_config(root: Path) -> _ImportLinter:
    config: _ImportLinter = tomllib.loads((root / "pyproject.toml").read_text())["tool"]["importlinter"]
    return config


_NOT_IMPORTED = {("blueprint", "any_knowledge")}
_META_PACKAGES = {"blueprint_engine"}


def _declared_workspace_edges(root: Path) -> set[tuple[str, str]]:
    projects = {
        pyproject: tomllib.loads(pyproject.read_text())["project"]
        for directory in member_paths(root).values()
        for pyproject in [root / directory / "pyproject.toml"]
    }
    import_name = {
        _normalize(project["name"]): next(p.name for p in (pyproject.parent / "src").iterdir() if p.is_dir() and p.name.isidentifier())
        for pyproject, project in projects.items()
    }
    edges: set[tuple[str, str]] = set()
    for project in projects.values():
        specs = list(project.get("dependencies", []))
        for extra in project.get("optional-dependencies", {}).values():
            specs += extra
        for spec in specs:
            dep = _normalize(re.split(r"[\s<>=!~;\[]", spec.strip(), maxsplit=1)[0])
            if dep in import_name and import_name[_normalize(project["name"])] not in _META_PACKAGES:
                edges.add((import_name[_normalize(project["name"])], import_name[dep]))
    return edges - _NOT_IMPORTED


def _roots_problems(root: Path) -> list[str]:
    config = _importlinter_config(root)
    roots = set(config["root_packages"])
    on_disk = _src_import_names(root)
    found = [f"[tool.importlinter] root_packages differs from packages/*/src: {sorted(roots ^ on_disk)}"] if roots != on_disk else []
    for contract in config["contracts"]:
        if contract.get("type") == "private_modules" and "packages_with_private_modules" not in contract:
            continue
        listed = set(
            contract.get("source_modules")
            or contract.get("modules")
            or contract.get("packages_with_private_modules")
            or contract.get("ancestors")
            or []
        )
        if len({name.split(".")[0] for name in listed}) == 1:
            continue
        if listed != roots:
            found.append(f"contract {contract.get('name')!r} lists a different package set: {sorted(listed ^ roots)}")
    return found


def _cycle_problems(root: Path) -> list[str]:
    edges: dict[str, set[str]] = {}
    for importer, imported in _declared_workspace_edges(root):
        if importer != imported:
            edges.setdefault(importer, set()).add(imported)
    try:
        TopologicalSorter(edges).prepare()
    except CycleError as error:
        return [f"shelf packages declare a dependency cycle: {' -> '.join(error.args[1])}"]
    return []


def _allowlist(allowlist: dict[str, object], section: str) -> dict[str, str]:
    entry = allowlist.get(section, {})
    return entry if isinstance(entry, dict) else {}


class _BodyDup(TypedDict, total=False):
    names: list[str]
    reason: str


def _body_dup_rows(allowlist: dict[str, object]) -> list[_BodyDup]:
    raw = allowlist.get("body_dup", [])
    rows = raw if isinstance(raw, list) else []
    return [
        _BodyDup(names=[str(n) for n in row.get("names", [])], reason=str(row.get("reason", ""))) for row in rows if isinstance(row, dict)
    ]


def _bound_problems(root: Path, allowlist: dict[str, object]) -> list[str]:
    allow = _allowlist(allowlist, "dep_upper_bound")
    offenders = [(pkg, spec) for pkg, spec in arch_rules.unbounded_deps(root) if arch_rules.dep_name(spec) not in allow]
    return [f"runtime deps without an upper bound (add `<X` or allowlist w/ reason): {offenders}"] if offenders else []


def _duplication_problems(facts: list[arch_rules.FunctionFact], allowlist: dict[str, object]) -> list[str]:
    allowed = {frozenset(row.get("names", [])) for row in _body_dup_rows(allowlist)}
    within = [
        (a.file, a.name, b.file, b.name)
        for a, b in arch_rules.body_dups(facts, cross_package=False)
        if frozenset({a.name, b.name}) not in allowed
    ]
    across = [(a.file, a.name, b.file, b.name) for a, b in arch_rules.body_dups(facts, cross_package=True)]
    found = [f"duplicated function bodies within a package (extract a canonical impl): {within}"] if within else []
    if across:
        found.append(
            "function bodies duplicated across packages (lift the shared body to one package; filing a task does not pass the gate): "
            f"{across}"
        )
    return found


def _collision_problems(facts: list[arch_rules.FunctionFact], allowlist: dict[str, object]) -> list[str]:
    allow = _allowlist(allowlist, "name_collision")
    pairs = arch_rules.name_collisions(facts, cross_package=False)
    collisions = [(a.file, b.file, a.name) for a, b in pairs if a.name not in allow]
    return [f"private helper names reused across files (lift to a shared module): {collisions}"] if collisions else []


def _reason_problems(allowlist: dict[str, object]) -> list[str]:
    found = [
        f"{section} allowlist entry {name!r} has no reason"
        for section in ("dep_upper_bound", "name_collision")
        for name, reason in _allowlist(allowlist, section).items()
        if not reason.strip()
    ]
    return found + [
        f"body_dup allowlist entry {row.get('names')} has no reason"
        for row in _body_dup_rows(allowlist)
        if not row.get("reason", "").strip()
    ]


def scan(root: Path) -> list[str]:
    facts = arch_rules.function_facts(root)
    allowlist = arch_rules.load_allowlist(root)
    return [
        *_roots_problems(root),
        *_cycle_problems(root),
        *_bound_problems(root, allowlist),
        *_duplication_problems(facts, allowlist),
        *_collision_problems(facts, allowlist),
        *_reason_problems(allowlist),
    ]


_TOTAL = """
def {name}(items):
    total = 0
    for item in items:
        total += item
    return total
"""
_PRODUCT = """
def {name}(items):
    total = 1
    for item in items:
        total *= item
    return total
"""


def _two_packages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: str, second: str) -> list[arch_rules.FunctionFact]:
    for package, source in (("pa", first), ("pb", second)):
        module = tmp_path / "packages" / package / "src" / package / "mod.py"
        module.parent.mkdir(parents=True)
        module.write_text(source)
    monkeypatch.setattr(arch_rules, "_ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    for directory in (tmp_path / "packages").iterdir():
        (directory / "pyproject.toml").write_text('[project]\nname="fixture"\n')
    return arch_rules.function_facts()


def test_cross_package_check_reports_a_renamed_identical_body(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    facts = _two_packages(tmp_path, monkeypatch, _TOTAL.format(name="add_up"), _TOTAL.format(name="sum_all"))
    assert [(a.name, b.name) for a, b in arch_rules.body_dups(facts, cross_package=True)] == [("add_up", "sum_all")]


def test_cross_package_check_passes_bodies_of_a_different_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    facts = _two_packages(tmp_path, monkeypatch, _TOTAL.format(name="fold"), _PRODUCT.format(name="fold"))
    assert arch_rules.body_dups(facts, cross_package=True) == []


_HELPER = "def _helper(items):\n    return [item for item in items]\n"


def _seeded_repo(tmp_path: Path, modules: dict[str, str], allowlist: str = "") -> Path:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers=["packages/*"]\n[tool.importlinter]\nroot_packages = ["pa"]\ncontracts = []\n'
    )
    package = tmp_path / "packages" / "pa"
    (package / "src" / "pa").mkdir(parents=True)
    (package / "pyproject.toml").write_text('[project]\nname = "pa"\ndependencies = []\n')
    for name, source in modules.items():
        (package / "src" / "pa" / name).write_text(source)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "arch_allowlist.toml").write_text(allowlist)
    return tmp_path


def test_scan_holds_a_repo_without_a_reused_private_name(tmp_path: Path) -> None:
    assert scan(_seeded_repo(tmp_path, {"one.py": _HELPER, "two.py": _HELPER.replace("_helper", "_other")})) == []


def test_scan_reports_a_private_helper_name_reused_in_one_package(tmp_path: Path) -> None:
    problems = scan(_seeded_repo(tmp_path, {"one.py": _HELPER, "two.py": _HELPER}))
    assert len(problems) == 1
    assert "private helper names reused across files" in problems[0]
    assert "_helper" in problems[0]


def test_scan_passes_a_reused_name_the_allowlist_explains(tmp_path: Path) -> None:
    root = _seeded_repo(tmp_path, {"one.py": _HELPER, "two.py": _HELPER}, '[name_collision]\n_helper = "two parsers, one name"\n')
    assert scan(root) == []


def test_scan_reports_an_allowlist_entry_with_no_reason(tmp_path: Path) -> None:
    root = _seeded_repo(tmp_path, {"one.py": _HELPER}, '[name_collision]\n_helper = ""\n')
    assert scan(root) == ["name_collision allowlist entry '_helper' has no reason"]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('def test_new():\n    assert (_ROOT / "packages").is_dir()\n', True),
        ('def files():\n    return list(_ROOT.rglob("*.py"))\ndef test_new():\n    assert files()\n', True),
        ("from owner import repo_scan\ndef test_new():\n    assert not repo_scan(_ROOT)\n", True),
        ("def test_planted(tmp_path):\n    assert tmp_path.is_dir()\n", False),
        ("def test_pure():\n    assert 1 + 1 == 2\n", False),
    ],
)
def test_a_narrowed_rule_file_rejects_an_unscanned_real_tree_test(tmp_path: Path, source: str, *, expected: bool) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_arch_new.py").write_text(source)
    (tmp_path / "pyproject.toml").write_text('[tool.gate-runner.python.repo-reads]\n"test_arch_new.py" = ["!packages/*/src/*"]\n')
    assert bool(arch_tests.self_test_problems(tmp_path, "test_arch_new")) is expected


@pytest.mark.parametrize(("back_edge", "cycles"), [("", 0), ('"pa"', 1)])
def test_scan_lets_packages_import_each_other_but_not_in_a_cycle(tmp_path: Path, back_edge: str, cycles: int) -> None:
    repo = _seeded_repo(tmp_path, {})
    (repo / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/*"]\n[tool.importlinter]\nroot_packages = ["pa", "pb"]\ncontracts = []\n'
    )
    for name, deps in (("pa", '"pb"'), ("pb", back_edge)):
        package = repo / "packages" / name
        (package / "src" / name).mkdir(parents=True, exist_ok=True)
        (package / "pyproject.toml").write_text(f'[project]\nname = "{name}"\ndependencies = [{deps}]\n')
    assert len([p for p in scan(repo) if "dependency cycle" in p]) == cycles
