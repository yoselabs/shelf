"""Architectural fitness rules — blocking, intra-package (ADR 0005).

Native reimplementation of a2kit's Rego policies (no OPA). These BLOCK on within-package
findings; cross-package body duplication blocks too (Article III, no redundancy). Cross-package
private-name collisions are not checked: the same name over different bodies is not redundancy.
"""

import re
import tomllib
from pathlib import Path
from typing import TypedDict

import pytest

from tools.arch_rules import arch_rules

_ROOT = Path(__file__).resolve().parent.parent


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name.strip().lower())


def _src_import_names(root: Path) -> set[str]:
    return {p.name for p in (root / "packages").glob("*/src/*") if p.is_dir() and p.name.isidentifier()}


class _Contract(TypedDict, total=False):
    name: str
    type: str
    source_modules: list[str]
    modules: list[str]
    packages_with_private_modules: list[str]
    ignore_imports: list[str]


class _ImportLinter(TypedDict):
    root_packages: list[str]
    contracts: list[_Contract]


def _importlinter_config(root: Path) -> _ImportLinter:
    config: _ImportLinter = tomllib.loads((root / "pyproject.toml").read_text())["tool"]["importlinter"]
    return config


#: Declared dependencies that are not imports, so the independence contract has no edge to ignore: `blueprint` locates the any-knowledge
#: templates with `find_spec`; `blueprint-engine` is a meta-package with no code, its dependencies are the product.
_NOT_IMPORTED = {("blueprint", "any_knowledge")}
_META_PACKAGES = {"blueprint_engine"}


def _declared_workspace_edges(root: Path) -> set[tuple[str, str]]:
    """(importing, imported) import-name pairs: each package's own dependencies and extras that name another workspace member."""
    projects = {pyproject: tomllib.loads(pyproject.read_text())["project"] for pyproject in (root / "packages").glob("*/pyproject.toml")}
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
    # A package added to packages/ and not to root_packages would sit outside both contracts.
    config = _importlinter_config(root)
    roots = set(config["root_packages"])
    on_disk = _src_import_names(root)
    found = [f"[tool.importlinter] root_packages differs from packages/*/src: {sorted(roots ^ on_disk)}"] if roots != on_disk else []
    for contract in config["contracts"]:
        if contract.get("type") == "private_modules" and "packages_with_private_modules" not in contract:
            continue  # no package list: it checks every root package, so none can sit outside it
        listed = set(contract.get("source_modules") or contract.get("modules") or contract.get("packages_with_private_modules") or [])
        if len({name.split(".")[0] for name in listed}) == 1:
            continue  # scoped inside one package (blueprint's own layering): not a package-set contract
        if listed != roots:
            found.append(f"contract {contract.get('name')!r} lists a different package set: {sorted(listed ^ roots)}")
    return found


def _independence_problems(root: Path) -> list[str]:
    # The only allowed sibling edges are the ones a package declares in its own pyproject; two lists, kept equal here.
    independence = next(c for c in _importlinter_config(root)["contracts"] if c.get("type") == "independence")
    pairs = (edge.split("->") for edge in independence.get("ignore_imports", []))
    allowed = {(importer.strip().split(".")[0], imported.strip().split(".")[0]) for importer, imported in pairs}
    declared = _declared_workspace_edges(root)
    if allowed == declared:
        return []
    return [f"ignore_imports vs declared deps: only ignored {sorted(allowed - declared)}, only declared {sorted(declared - allowed)}"]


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
    # RG004 -- an unbounded dep breaks silently on a major bump (see ADR 0001's ethos).
    allow = _allowlist(allowlist, "dep_upper_bound")
    offenders = [(pkg, spec) for pkg, spec in arch_rules.unbounded_deps(root) if arch_rules.dep_name(spec) not in allow]
    return [f"runtime deps without an upper bound (add `<X` or allowlist w/ reason): {offenders}"] if offenders else []


def _duplication_problems(facts: list[arch_rules.FunctionFact], allowlist: dict[str, object]) -> list[str]:
    # RG001 -- copy-pasted / renamed-but-identical bodies WITHIN one package should be one function.
    allowed = {frozenset(row.get("names", [])) for row in _body_dup_rows(allowlist)}
    within = [
        (a.file, a.name, b.file, b.name)
        for a, b in arch_rules.body_dups(facts, cross_package=False)
        if frozenset({a.name, b.name}) not in allowed
    ]
    # Article III -- one implementation of a behaviour per repo. No allowlist: the only exits are
    # lifting the shared body to one package or fixing the check.
    across = [(a.file, a.name, b.file, b.name) for a, b in arch_rules.body_dups(facts, cross_package=True)]
    found = [f"duplicated function bodies within a package (extract a canonical impl): {within}"] if within else []
    if across:
        found.append(
            "function bodies duplicated across packages (lift the shared body to one package; filing a task does not pass the gate): "
            f"{across}"
        )
    return found


def _collision_problems(facts: list[arch_rules.FunctionFact], allowlist: dict[str, object]) -> list[str]:
    # RG002 -- the same private helper name in two files usually means a re-implementation.
    allow = _allowlist(allowlist, "name_collision")
    pairs = arch_rules.name_collisions(facts, cross_package=False)
    collisions = [(a.file, b.file, a.name) for a, b in pairs if a.name not in allow]
    return [f"private helper names reused across files (lift to a shared module): {collisions}"] if collisions else []


def _reason_problems(allowlist: dict[str, object]) -> list[str]:
    # RG003 -- a suppression without a rationale is how rules rot.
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
    """The whole-repo rules of this module: the arch-scans step and `just preflight` run them (tools.scan_rules), not a pytest worker."""
    facts = arch_rules.function_facts(root)
    allowlist = arch_rules.load_allowlist(root)
    return [
        *_roots_problems(root),
        *_independence_problems(root),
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
    monkeypatch.setattr(arch_rules, "_PACKAGES", tmp_path / "packages")
    return arch_rules.function_facts()


def test_cross_package_check_reports_a_renamed_identical_body(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    facts = _two_packages(tmp_path, monkeypatch, _TOTAL.format(name="add_up"), _TOTAL.format(name="sum_all"))
    assert [(a.name, b.name) for a, b in arch_rules.body_dups(facts, cross_package=True)] == [("add_up", "sum_all")]


def test_cross_package_check_passes_bodies_of_a_different_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    facts = _two_packages(tmp_path, monkeypatch, _TOTAL.format(name="fold"), _PRODUCT.format(name="fold"))
    assert arch_rules.body_dups(facts, cross_package=True) == []


_HELPER = "def _helper(items):\n    return [item for item in items]\n"


def _seeded_repo(tmp_path: Path, modules: dict[str, str], allowlist: str = "") -> Path:
    """A one-package repo that holds every rule of `scan`, with `modules` (file name -> source) as the package's code."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.importlinter]\nroot_packages = ["pa"]\n[[tool.importlinter.contracts]]\n'
        'name = "independent"\ntype = "independence"\nmodules = ["pa"]\nignore_imports = []\n'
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
    # The 2026-12-20 red: the rule lived in the long pytest step and arrived last; the scan is the same check, run in the arch-scans step.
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
