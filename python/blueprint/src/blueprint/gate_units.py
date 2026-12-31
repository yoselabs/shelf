from __future__ import annotations

import ast
import configparser
import hashlib
import json
import logging
import re
import shlex
import tomllib
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from gate_runner.receipts import execution_key

from blueprint import gate_observed
from blueprint.config import UnitConfig, tool
from blueprint.gate_references import References, references
from blueprint.model import as_strs, toml_table
from blueprint.tools import coverage as coverage_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

COVERAGE_MODES = ("coverage", "pytest-cov")
UNCACHED = "uncached"
_SOURCE_ROOTS = ("", "src")
_SKIP_PARTS = frozenset({"__pycache__", ".venv", "node_modules", ".git", ".claude"})
_REFUSED = "observe refused:"
_NATIVE = re.compile(rb"\bdir_fd\b|\bos\.fwalk\b|^[ \t]*(?:import|from)[ \t]+(?:ctypes|mmap|cffi)\b", re.MULTILINE)
_NOT_INPUTS = frozenset({".py", ".pyc", ".pyo", ".DS_Store", ".swp"})


@dataclass(frozen=True)
class Unit:
    name: str
    paths: tuple[str, ...]
    reads: tuple[str, ...] = ()
    observe: bool = False


@dataclass(frozen=True)
class Config:
    units: tuple[Unit, ...]
    coverage: str = ""
    floor: float | None = None
    pytest_args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    problems: tuple[str, ...] = ()
    test_roots: tuple[str, ...] = ("tests",)

    def unit_of(self, path: str) -> Unit | None:
        return next((u for u in self.units if path in u.paths), None)


def load(repo: Path) -> Config | None:
    config = read_config(repo)
    return config if config.units or config.problems else None


def read_config(repo: Path) -> Config:
    manifest = repo / "pyproject.toml"
    try:
        data = tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        return Config((), problems=(f"{manifest}: cannot read test units: {exc}",))
    test = tool(repo, pyproject=data)[0].test
    roots = _unit_test_roots(repo, data)
    units, problems = _declared_units(repo, test.units, roots)
    return Config(
        tuple(units),
        test.coverage if test.coverage in COVERAGE_MODES else "",
        test.floor,
        test.pytest_args,
        dict(test.env),
        tuple(problems),
        roots,
    )


def _has_glob(path: str) -> bool:
    return any(c in path for c in "*?[")


def _glob_paths(repo: Path, name: str, paths: list[str], problems: list[str]) -> list[str]:
    out: list[str] = []
    for path in paths:
        if not _has_glob(path):
            out.append(path)
            continue
        found = [p.relative_to(repo).as_posix() for p in sorted(repo.glob(path))]
        found = [rel for rel in found if not _SKIP_PARTS & set(rel.split("/"))]
        if found:
            out += found
        else:
            problems.append(f"unit {name}: `{path}` matches nothing")
    unique = list(dict.fromkeys(out))
    return sorted(unique) if any(_has_glob(p) for p in paths) else unique


def _is_test_file(path: Path) -> bool:
    return path.suffix == ".py" and (path.name.startswith("test_") or path.stem.endswith("_test"))


def _unclaimed(repo: Path, roots: tuple[str, ...], claimed: set[str]) -> list[str]:
    found: set[str] = set()

    def walk(directory: Path) -> None:
        for child in sorted(directory.iterdir()):
            rel = child.relative_to(repo).as_posix()
            if _SKIP_PARTS & set(child.relative_to(repo).parts) or any(rel == c or rel.startswith(c + "/") for c in claimed):
                continue
            if child.is_file():
                if _is_test_file(child):
                    found.add(rel)
            elif any(c.startswith(rel + "/") for c in claimed):
                walk(child)
            elif any(_is_test_file(f) and not _SKIP_PARTS & set(f.relative_to(repo).parts) for f in sorted(child.rglob("*.py"))):
                found.add(rel)

    for root in roots:
        if (repo / root).is_dir():
            walk(repo / root)
    return sorted(found)


def _declared_units(repo: Path, declared: dict[str, UnitConfig], roots: tuple[str, ...]) -> tuple[list[Unit], list[str]]:
    problems: list[str] = []
    units: list[Unit] = []
    rest_name = ""
    rest_paths: list[str] = []
    for name in sorted(declared):
        spec = declared[name]
        is_rest = spec.rest
        paths = list(spec.paths)
        if (not paths and not is_rest) or not all(paths):
            problems.append(f"unit {name}: paths must be a non-empty list of paths")
            continue
        expanded = _glob_paths(repo, name, paths, problems)
        problems += [f"unit {name}: reads `{g}` matches nothing" for g in spec.reads if not read_files(repo, g)]
        if is_rest and rest_name:
            problems.append(f"unit {name}: only one unit may be `rest = true` (already {rest_name})")
        elif is_rest:
            rest_name, rest_paths = name, expanded
        else:
            units.append(Unit(name, tuple(expanded), spec.reads, spec.observe))
    if rest_name:
        claimed = {p for u in units for p in u.paths} | set(rest_paths)
        owned = sorted({*rest_paths, *_unclaimed(repo, roots, claimed)})
        if owned:
            units.append(Unit(rest_name, tuple(owned), declared[rest_name].reads, declared[rest_name].observe))
    return sorted(units, key=lambda u: u.name), problems


def _unit_test_roots(repo: Path, data: dict[str, object]) -> tuple[str, ...]:
    declared = toml_table(data, "tool", "pytest", "ini_options").get("testpaths")
    roots = shlex.split(declared) if isinstance(declared, str) else as_strs(declared)
    for name, section in (("pytest.ini", "pytest"), ("tox.ini", "pytest"), ("setup.cfg", "tool:pytest")):
        if (repo / name).is_file():
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(repo / name)
            roots = shlex.split(parser.get(section, "testpaths", fallback="")) or roots
            break
    return tuple(dict.fromkeys(["tests", *roots]))


def within(path: str, folder: str) -> bool:
    name = path.partition("::")[0]
    return folder in {".", name} or name.startswith(f"{folder}/")


def uncovered_test_folders(repo: Path, config: Config) -> list[str]:
    paths = [repo / path for unit in config.units for path in unit.paths]
    return sorted(
        {
            file.parent.relative_to(repo).as_posix()
            for root in config.test_roots
            for pattern in ("test_*.py", "*_test.py")
            for file in (repo / root).rglob(pattern)
            if file.is_file()
            and not _SKIP_PARTS & set(file.relative_to(repo).parts)
            and not any(file == path or file.is_relative_to(path) for path in paths)
        }
    )


class Reader:
    def __init__(self, cache: Path | None = None, env: Mapping[str, str] | None = None) -> None:
        self.cache = cache
        self.env: Mapping[str, str] = env or {}
        self._bytes: dict[Path, bytes] = {}
        self._parsed: dict[Path, tuple[tuple[tuple[str, ...], ...], bool]] = {}
        self._project: dict[Path, str] = {}
        self._references: dict[Path, References] = {}

    def data(self, file: Path) -> bytes:
        if file not in self._bytes:
            self._bytes[file] = file.read_bytes()
        return self._bytes[file]

    def parsed(self, repo: Path, file: Path) -> tuple[tuple[tuple[str, ...], ...], bool]:
        if file not in self._parsed:
            try:
                tree = ast.parse(self.data(file).decode("utf-8"))
            except (OSError, SyntaxError, UnicodeDecodeError, ValueError) as exc:
                message = f"{file}: cannot parse imports: {exc}"
                raise ValueError(message) from exc
            else:
                self._parsed[file] = (tuple(tuple(n) for n in _import_names(repo, file, tree)), _computes_imports(tree))
        return self._parsed[file]

    def references(self, repo: Path, file: Path) -> References:
        if file not in self._references:
            self._references[file] = references(repo, file, self.data(file), lambda parts: _module_file(repo, parts))
        return self._references[file]

    def project(self, repo: Path, config: Config) -> str:
        if repo not in self._project:
            self._project[repo] = _project_part(repo, config, self)
        return self._project[repo]


def _files(repo: Path, rel: str) -> list[Path]:
    root = repo / rel
    if root.is_file():
        return [root]
    return sorted(p for p in root.rglob("*") if p.is_file() and not _SKIP_PARTS & set(p.relative_to(repo).parts))


def _module_file(repo: Path, parts: list[str]) -> Path | None:
    for base in _SOURCE_ROOTS:
        root = repo / base if base else repo
        as_file = root.joinpath(*parts).with_suffix(".py")
        if as_file.is_file():
            return as_file
        as_package = root.joinpath(*parts, "__init__.py")
        if as_package.is_file():
            return as_package
    return None


def _initializers(repo: Path, module: Path) -> list[Path]:
    found = []
    for parent in module.parents:
        if parent == repo or repo not in parent.parents:
            break
        if (parent / "__init__.py").is_file():
            found.append(parent / "__init__.py")
    return found


def _import_names(repo: Path, file: Path, tree: ast.AST) -> list[list[str]]:
    package = file.relative_to(repo).with_suffix("").parts[:-1]
    if package and package[0] == "src":
        package = package[1:]
    names: list[list[str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name.split(".") for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = list(package[: len(package) - node.level + 1]) if node.level else []
            if node.level and node.level > len(package) + 1:
                continue
            head = base + (node.module.split(".") if node.module else [])
            names.append(head)
            names += [[*head, alias.name] for alias in node.names if alias.name != "*"]
    return names


def reached(repo: Path, starts: list[Path], reader: Reader | None = None) -> set[Path]:
    reader = reader or Reader()
    seen: set[Path] = set()
    queue = list(starts)
    while queue:
        file = queue.pop()
        if file in seen or file.suffix != ".py":
            continue
        seen.add(file)
        refs = reader.references(repo, file)
        queue += [target for ref in refs.files for target in (ref, *_initializers(repo, ref))]
        for parts in reader.parsed(repo, file)[0]:
            target = _module_file(repo, list(parts))
            if target is not None:
                queue += [target, *_initializers(repo, target)]
    return seen


def _computes_imports(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""
        if target in {"import_module", "__import__"} and not (node.args and isinstance(node.args[0], ast.Constant)):
            return True
    return False


def _top_package(repo: Path, file: Path) -> Path:
    rel = file.relative_to(repo).parts
    depth = 2 if rel[0] == "src" and len(rel) > 2 else 1
    return repo.joinpath(*rel[:depth]) if len(rel) > depth else file.parent


def _project_part(repo: Path, config: Config, reader: Reader) -> str:
    try:
        data = tomllib.loads(reader.data(repo / "pyproject.toml").decode("utf-8"))
    except FileNotFoundError:
        return ""
    tool = data.get("tool", {})
    seen = {
        "project": data.get("project", {}),
        "groups": data.get("dependency-groups", {}),
        "pytest": {k: v for k, v in tool.get("pytest", {}).get("ini_options", {}).items() if k != "testpaths"},
        "coverage": tool.get("coverage", {}),
        "uv": tool.get("uv", {}),
    }
    seen["blueprint-test"] = {"pytest-args": config.pytest_args, "env": config.env}
    return json.dumps(seen, sort_keys=True, default=repr)


def with_settings(plan: str, settings: Config) -> str:
    seen = json.dumps([settings.pytest_args, settings.env], sort_keys=True)
    digest = hashlib.sha256(seen.encode()).hexdigest()[:12]
    lines = (line.partition("\t") for line in plan.splitlines())
    return "".join(f"{path}\t{key}-{digest}\n" if key else f"{path}\t\n" for path, _, key in lines if path)


def keys(repo: Path, config: Config, *, env: Mapping[str, str] | None = None, cache: Path | None = None) -> dict[str, str]:
    reader = Reader(cache, {**(env or {}), **config.env})
    execution = execution_key(repo, {**(env or {}), **config.env})
    return {unit.name: key(repo, unit, reader, config, execution=execution) for unit in config.units}


def static_keys(repo: Path, config: Config, *, env: Mapping[str, str] | None = None) -> dict[str, str]:
    reader = Reader()
    execution = execution_key(repo, {**(env or {}), **config.env})
    found: dict[str, str] = {}
    for unit in config.units:
        try:
            found[unit.name] = _static(repo.resolve(), unit, reader, config, execution=execution)[0]
        except (OSError, UnicodeError, ValueError):
            found[unit.name] = ""
    return found


def read_files(repo: Path, glob: str) -> list[Path]:
    return [f for f in sorted(repo.glob(_files_glob(glob))) if f.is_file() and not _SKIP_PARTS & set(f.relative_to(repo).parts)]


def declared_reads(repo: Path) -> list[tuple[str, str]]:
    return [(unit.name, glob) for unit in read_config(repo).units for glob in unit.reads]


def _files_glob(glob: str) -> str:
    return f"{glob}/*" if glob.endswith("**") else glob


def key(
    repo: Path,
    unit: Unit,
    reader: Reader | None = None,
    config: Config | None = None,
    *,
    execution: str | None = None,
) -> str:
    repo = repo.resolve()
    try:
        static, reasons = _static(repo, unit, reader, config, execution=execution)
    except (OSError, UnicodeError, ValueError) as exc:
        logging.getLogger(__name__).warning("unit %s always runs: cannot parse/read inputs in %s: %s", unit.name, repo, exc)
        return UNCACHED + uuid.uuid4().hex[: 32 - len(UNCACHED)]
    if not reasons:
        return static
    cache = reader.cache if reader is not None else None
    refused = [reason for reason in reasons if reason.startswith(_REFUSED)]
    seen = gate_observed.load(cache, unit.name, static) if unit.observe and cache is not None and not refused else None
    if seen is not None:
        return gate_observed.digest(repo, static, seen, reader.env if reader is not None else {})
    logging.getLogger(__name__).warning("unit %s always runs: %s", unit.name, reasons[0])
    return UNCACHED + uuid.uuid4().hex[: 32 - len(UNCACHED)]


def _static(repo: Path, unit: Unit, reader: Reader | None, config: Config | None, *, execution: str | None) -> tuple[str, list[str]]:
    reader = reader or Reader()
    config = config or read_config(repo)
    own = [f for p in unit.paths for f in _files(repo, p)]
    folders = {repo, *(d for p in unit.paths for d in [repo / p, *(repo / p).parents] if d == repo or repo in d.parents)}
    starts = [*own, *(d / name for d in sorted(folders) for name in ("conftest.py", "__init__.py") if (d / name).is_file())]
    read = sorted({f for glob in unit.reads for f in read_files(repo, glob)})
    code = reached(repo, starts, reader)
    reasons = sorted({reason for file in code for reason in reader.references(repo, file).unresolved})
    if unit.observe and reasons:
        reasons += [f"{_REFUSED} {file.relative_to(repo)}: {hit}" for file in sorted(code) if (hit := _native(reader.data(file)))]
    beside = sorted(
        f
        for py in sorted(code - set(starts))
        for f in py.parent.iterdir()
        if f.is_file() and f.suffix not in _NOT_INPUTS and f.name not in _NOT_INPUTS
    )
    wide = {f for py in code if reader.parsed(repo, py)[1] for f in _files(repo, _top_package(repo, py).relative_to(repo).as_posix())}
    referenced = {file for py in code for file in reader.references(repo, py).files}
    files = sorted({*starts, *code, *read, *beside, *wide, *referenced})
    digest = hashlib.sha256()
    digest.update((execution if execution is not None else execution_key(repo, config.env)).encode())
    for file in files:
        digest.update(file.relative_to(repo).as_posix().encode())
        digest.update(b"\0")
        digest.update(reader.data(file))
    for rel in (uv_tool.LOCK, "pytest.ini", coverage_tool.RC, "setup.cfg", "tox.ini", ".python-version"):
        if (repo / rel).is_file():
            digest.update(rel.encode())
            digest.update(reader.data(repo / rel))
    try:
        project = reader.project(repo, config)
    except (UnicodeError, ValueError) as exc:
        message = f"pyproject.toml: {exc}"
        raise ValueError(message) from exc
    digest.update(project.encode())
    return digest.hexdigest()[:32], reasons


def _native(data: bytes) -> str:
    found = _NATIVE.search(data)
    return found.group(0).decode().strip() if found else ""


def identity_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:32]


def plan(repo: Path, config: Config, *, cached: set[str] | None = None, unit_keys: dict[str, str] | None = None) -> str:
    unit_keys = unit_keys if unit_keys is not None else keys(repo, config)
    lines: list[str] = []
    for unit in config.units:
        unit_key = unit_keys[unit.name]
        if cached is None:
            lines += [f"{path}\t{unit_key}\n" for path in unit.paths]
        elif unit_key.startswith(UNCACHED) or f"{unit.name}:{unit_key}" not in cached:
            lines += [f"{path}\t\n" for path in unit.paths]
    return "".join(lines)
