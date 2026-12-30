from __future__ import annotations

import ast
import fnmatch
import re
from typing import TYPE_CHECKING

from gate_runner_python.graph import member_dirs, workspace
from gate_runner_python.rules import Rules, _glob

if TYPE_CHECKING:
    from pathlib import Path

TEXT = (".py", ".feature", ".toml", ".just", ".json", ".yaml", ".yml", ".txt", ".cfg", ".ini", ".sh")
GENERIC_DIRS = frozenset({".config"})
_ROOT_CLIMB = re.compile(r"parents\[\s*([3-9]|\d\d+)\s*\]|(?:\.parent\s*){4,}")
_SPAWNS = re.compile(r"subprocess\.(?:run|call|check_call|check_output|Popen)\(")
_GIT_TOP = re.compile(r"--show-toplevel|--show-cdup|--show-superproject-working-tree|--git-common-dir")


def _root_hop(text: str) -> bool:
    return _ROOT_CLIMB.search(text) is not None or (_GIT_TOP.search(text) is not None and _SPAWNS.search(text) is not None)


def _texts(folder: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for path in sorted(folder.rglob("*")) if folder.is_dir() else ():
        if path.is_file() and path.suffix in TEXT and "__pycache__" not in path.parts:
            out[path.as_posix()] = path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: detect
    return out


def _test_texts(repo: Path) -> dict[str, dict[str, str]]:
    return {package: _texts(repo / directory / "tests") for package, directory in sorted(member_dirs(repo).items())}


def _names(token: str, text: str) -> bool:
    return re.search(rf"(?<![\w.-]){re.escape(token)}(?![\w-])", text) is not None


def _tokens(repo: Path, pattern: str) -> set[str]:
    rules = Rules(reads={pattern: ("*",)})
    files = rules.read_files(repo, "*")
    tokens = set(files) or {pattern.rstrip("/")}
    for rel in files:
        parts = rel.split("/")
        tokens.update("/".join(parts[:i]) for i in range(1, len(parts)) if "/".join(parts[:i]) not in GENERIC_DIRS)
    return {t for t in tokens if t}


def _loaded_plugins(repo: Path) -> dict[str, str]:
    conftest = repo / "conftest.py"
    if not conftest.is_file():
        return {}
    text = conftest.read_text(encoding="utf-8")
    found = {"conftest.py": text}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "pytest_plugins" for t in node.targets):
            for const in ast.walk(node.value):
                if isinstance(const, ast.Constant) and isinstance(const.value, str):
                    module = repo / (const.value.replace(".", "/") + ".py")
                    if module.is_file():
                        found[module.relative_to(repo).as_posix()] = module.read_text(encoding="utf-8")
    return found


def _covered(graph: dict[str, set[str]], readers: tuple[str, ...]) -> set[str]:
    dependents: dict[str, set[str]] = {d: set() for d in graph}
    for d, deps in graph.items():
        for dep in deps:
            dependents[dep].add(d)
    seen, queue = set(readers) & graph.keys(), [*readers]
    while queue:
        for d in dependents.get(queue.pop(), set()) - seen:
            seen.add(d)
            queue.append(d)
    return seen


def _naming(tests: dict[str, str], package: str, tokens: set[str], reached: set[str]) -> str | None:
    if package in reached:
        return None
    for where, text in tests.items():
        named = next((t for t in sorted(tokens) if _names(t, text)), None)
        if named:
            return f"{where} names {named}, but {package!r} is not mapped for it (nor depends on a mapped package)"
    return None


def _literals(source: str) -> str:
    tree = ast.parse(source)
    docs = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and n.body
        and isinstance(n.body[0], ast.Expr)
        and isinstance(n.body[0].value, ast.Constant)
    }
    return "\n".join(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs)


def _reads_by(hopping: dict[str, str], tokens: set[str]) -> str | None:
    for where, text in hopping.items():
        literals = _literals(text)
        named = next((t for t in sorted(tokens) if _names(t, literals)), None)
        if named:
            return f"{where} names {named}, but a change there selects no suite (no-effect)"
    return None


def audit(repo: Path, rules: Rules | None = None) -> list[str]:
    rules = rules or Rules.load(repo)
    graph, _ = workspace(repo)
    problems: list[str] = []
    plugin_text = _loaded_plugins(repo)
    tests = _test_texts(repo)
    for pattern, readers in sorted(rules.reads.items()):
        problems += [f"{pattern}: reader {name!r} is not a package" for name in readers if name not in graph]
        tokens = _tokens(repo, pattern)
        problems += [
            f"{pattern}: read by {where}, which loads into every suite: it cannot be mapped"
            for where, text in plugin_text.items()
            if any(_names(t, text) for t in tokens)
        ]
        reached = _covered(graph, readers)
        problems += [f"{pattern}: {found}" for package in sorted(graph) if (found := _naming(tests[package], package, tokens, reached))]
    hopping = {
        package: {where: text for where, text in tests[package].items() if where.endswith(".py") and _root_hop(text)}
        for package in sorted(graph)
    }
    for token_source in rules.no_effect:
        tokens = {t for t in Rules(reads={token_source: ("*",)}).read_files(repo, "*") if "/" in t}
        problems += [f"no-effect {token_source}: {found}" for package in sorted(graph) if (found := _reads_by(hopping[package], tokens))]
    mapped_anywhere = {n for names in rules.reads.values() for n in names}
    for package in sorted(graph.keys() - mapped_anywhere):
        for where, text in tests[package].items():
            if _root_hop(text):
                problems.append(f"{where} finds the repo root (parents[3] or deeper), but {package!r} is mapped for no root file")
                break
    return problems


_SKIPPED_TOPS = frozenset(
    {".git", ".venv", ".pytest_cache", ".ruff_cache", ".hypothesis", ".import_linter_cache", ".coverage", "node_modules", "__pycache__"}
)
_PACKAGE_PARTS = {"tests": "tests", "bench": "bench"}
_PACKAGE_FILES = ("README.md", "CHANGELOG.md", "pyproject.toml")


def _probes(repo: Path, directories: dict[str, str], source: str) -> set[str]:
    tops = {entry.name for entry in sorted(repo.iterdir())} - _SKIPPED_TOPS
    modules = {m.name: directory for directory in directories.values() for m in sorted((repo / directory / "src").glob("*")) if m.is_dir()}
    constants: set[str] = set()
    found: set[str] = set()
    tree = ast.parse(source)
    names = _named_names(tree)
    walks = any(_unnamed_walk(node, names) for node in ast.walk(tree))
    written = {
        id(n)
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in {"write_text", "write_bytes"}
        for n in (*ast.walk(call.func.value), *(arg for arg in call.args if isinstance(arg, ast.Constant)))
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in written:
                continue
            constants.add(node.value)
            top = re.split(r"[/\\]", node.value)[0]
            if top in tops:
                found.add(top)
            continue
        if isinstance(node, ast.Import):
            heads = {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            heads = {node.module.split(".")[0]}
        else:
            continue
        found.update(modules[h] for h in heads if h in modules)
        found.update("tools" for h in heads if h == "tools")
    probes = {_probe(repo, directories, top) for top in found}
    if walks:
        probes.add(WALK)
    return probes | _package_probes(directories, found, constants)


def _package_probes(directories: dict[str, str], found: set[str], constants: set[str]) -> set[str]:
    probes: set[str] = set()
    for directory in directories.values():
        if not any(directory == top or directory.startswith(top + "/") for top in found):
            continue
        probes.update(
            f"{directory}/{part}/x.py" for part, name in _PACKAGE_PARTS.items() if any(name in re.split(r"[/\\]", c) for c in constants)
        )
        probes.update(f"{directory}/{name}" for name in _PACKAGE_FILES if name in constants)
        if any("changes" in re.split(r"[/\\]", c) for c in constants):
            probes.add(f"{directory}/changes/x.md")
    return probes


WALK = "(a walk of the repo)"
_WALKERS = frozenset({"rglob", "glob", "iterdir", "scandir"})


def _named(node: ast.AST, names: frozenset[str] = frozenset()) -> bool:
    return any(
        (isinstance(n, ast.Constant) and isinstance(n.value, str)) or (isinstance(n, ast.Name) and n.id in names) for n in ast.walk(node)
    )


def _named_names(tree: ast.AST) -> frozenset[str]:
    found: set[str] = {a.arg for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for a in n.args.args}
    found |= {"tmp_path", "tmp_path_factory", "tmpdir"}
    for _ in range(3):
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and _named(node.value, frozenset(found)):
                found.update(t.id for t in node.targets if isinstance(t, ast.Name))
            elif isinstance(node, (ast.For, ast.comprehension)) and _named(node.iter, frozenset(found)):
                found.update(n.id for n in ast.walk(node.target) if isinstance(n, ast.Name))
    return frozenset(found)


def _pattern_names_a_path(call: ast.Call) -> bool:
    first = call.args[0] if call.args else None
    return isinstance(first, ast.Constant) and isinstance(first.value, str) and "/" in first.value and first.value[0] not in "*?[/"


def _unnamed_walk(node: ast.AST, names: frozenset[str]) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr in _WALKERS:
        return not _named(func.value, names) and not _pattern_names_a_path(node)
    if isinstance(func, ast.Attribute) and func.attr == "walk" and isinstance(func.value, ast.Name) and func.value.id == "os":
        return not any(_named(arg, names) for arg in node.args)
    return False


def _probe(repo: Path, directories: dict[str, str], top: str) -> str:
    if (directory := next((d for d in directories.values() if d == top or d.startswith(top + "/")), None)) is not None:
        return f"{directory}/src/x.py"
    return f"{top}/x.py" if (repo / top).is_dir() else top


def audit_repo_tests(repo: Path, rules: Rules | None = None) -> list[str]:
    rules = rules or Rules.load(repo)
    if not rules.repo_tests:
        return []
    problems: list[str] = []
    directories = member_dirs(repo)
    for test in sorted((repo / rules.repo_tests).rglob("test_*.py")):
        patterns = [p for key, paths in rules.repo_reads.items() if key == "*" or fnmatch.fnmatchcase(test.name, key) for p in paths]
        if not rules.keyed(test.name):
            problems.append(f"{test.name} is not keyed in [tool.gate-runner.python.repo-reads]: it runs on every change")
            continue
        uncovered = [
            probe
            for probe in sorted(_probes(repo, directories, test.read_text(encoding="utf-8")))
            if not any(_glob(probe, p.removeprefix("!")) for p in patterns)
        ]
        problems.extend(
            f"{test.name} walks the repo without naming a path ({probe}): key it `*` (reads all) or `!*` (declared not read)"
            if probe == WALK
            else f"{test.name} names {probe.split('/')[0]!r} ({probe}), which no pattern of its repo-reads key covers"
            for probe in uncovered
        )
    return problems
