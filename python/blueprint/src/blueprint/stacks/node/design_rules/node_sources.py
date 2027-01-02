from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint.engine import ownership
from blueprint.stacks.node.part_scope import configured_parts

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit

FRAMEWORKS = frozenset({"fastify", "express", "hono", "koa"})
_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
_TOKENS = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[\w$]+|[^\s]""")
_ROOT_FILE_PARTS = 2
_CALL_TOKENS = 4
type ExportTarget = str | dict[str, ExportTarget] | list[ExportTarget] | None


def normalized(path: PurePosixPath) -> str:
    parts: list[str] = []
    for part in path.parts:
        if part == ".." and parts and parts[-1] != "..":
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts) or "."


def package(specifier: str) -> str:
    return "/".join(specifier.split("/", 2)[:2]) if specifier.startswith("@") else specifier.split("/", 1)[0]


def tokens(text: str) -> list[str]:
    return [token for token in _TOKENS.findall(text) if not token.startswith(("//", "/*"))]


def is_test(path: str) -> bool:
    file = PurePosixPath(path)
    return bool({"test", "tests", "__tests__", "e2e"}.intersection(file.parts)) or file.stem.endswith((".test", ".spec"))


def is_config(path: str) -> bool:
    file = PurePosixPath(path)
    return (
        ".config" in file.parts
        or file.name.startswith(".")
        or ".config." in file.name
        or file.name.startswith(("vitest.setup.", "vitest.workspace.", "vite-env.", "eslint.", "prettier."))
    )


def role(path: str) -> str:
    stem = PurePosixPath(path).stem
    return next((name for name in ("routes", "service", "repository") if stem == name or stem.endswith(f".{name}")), "")


def _export_targets(value: ExportTarget) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, dict):
        return tuple(path for child in value.values() for path in _export_targets(child))
    if isinstance(value, list):
        return tuple(path for child in value for path in _export_targets(child))
    return ()


@dataclass(frozen=True)
class WorkspacePart:
    root: str
    name: str
    web: bool
    contracts: tuple[str, ...]

    def feature(self, path: str) -> str | None:
        local = PurePosixPath(path).relative_to(PurePosixPath(self.root)).parts
        return local[1] if len(local) > _ROOT_FILE_PARTS and local[0] == "src" else None

    def composition(self, path: str) -> bool:
        local = PurePosixPath(path).relative_to(PurePosixPath(self.root)).parts
        return len(local) == _ROOT_FILE_PARTS and local[0] == "src"


@dataclass(frozen=True)
class SourceImport:
    path: str
    line: int
    specifier: str
    type_only: bool


def _import(hit: Hit, text: str) -> SourceImport | None:
    tokens: list[str] = [token for token in _TOKENS.findall(text) if not token.startswith(("//", "/*"))]
    if not tokens:
        return None
    source = ""
    type_only = False
    if tokens[0] in {"import", "export"} and len(tokens) > 1 and tokens[1] != "(":
        at = tokens.index("from") + 1 if "from" in tokens else 1
        if at < len(tokens) and tokens[at].startswith(("'", '"')):
            source = tokens[at][1:-1]
        type_only = tokens[1] == "type"
        if tokens[1] == "{" and "}" in tokens:
            bindings = [binding.strip() for binding in " ".join(tokens[2 : tokens.index("}")]).split(",") if binding.strip()]
            type_only = bool(bindings) and all(binding.startswith("type ") and not binding.startswith("type as ") for binding in bindings)
    elif len(tokens) >= _CALL_TOKENS and tokens[0] in {"import", "require"} and tokens[1] == "(" and tokens[2].startswith(("'", '"')):
        source = tokens[2][1:-1]
    return SourceImport(hit.path, hit.line, source, type_only) if source else None


class Sources:
    def __init__(self, repo: Path, files: Sequence[str], hits: Sequence[Hit]) -> None:
        self.files = frozenset(files)
        parts = configured_parts(repo)
        self.parts: dict[str, WorkspacePart] = {}
        for part in parts:
            parent = PurePosixPath(part.folder)
            manifest = repo / parent / "package.json"
            data = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
            exports = data.get("exports", {})
            targets = _export_targets(exports.get("./contract")) if isinstance(exports, dict) else ()
            deps = {
                key
                for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
                for key in data.get(section, {})
            }
            self.parts[str(parent)] = WorkspacePart(str(parent), data.get("name", ""), bool(FRAMEWORKS.intersection(deps)), targets)
        indexed = {part.folder: part for part in parts}
        self.owners = {path: self.parts[owner.folder] if (owner := ownership.owner_from(path, indexed.get)) else None for path in files}
        data_by_path: dict[str, bytes] = {}
        imports: list[SourceImport] = []
        self.queries: list[Hit] = []
        for hit in hits:
            rule = hit.rule.removesuffix("-tsx")
            if rule in {"node-design-query", "node-design-client-query"}:
                self.queries.append(hit)
            if rule != "node-design-import":
                continue
            if hit.path not in data_by_path:
                data_by_path[hit.path] = (repo / hit.path).read_bytes()
            statement = data_by_path[hit.path][hit.start : hit.end].decode("utf-8")
            imported = _import(hit, statement)
            if imported is not None:
                imports.append(imported)
        self.imports = tuple(imports)
        self.facts = tuple(
            hit
            for hit in hits
            if hit.rule.removesuffix("-tsx")
            in {"node-design-binding", "node-design-scope", "node-design-write", "node-design-class", "node-design-method"}
        )
        self._data = data_by_path
        self._repo = repo

    def text(self, hit: Hit) -> str:
        if hit.path not in self._data:
            self._data[hit.path] = (self._repo / hit.path).read_bytes()
        return self._data[hit.path][hit.start : hit.end].decode("utf-8")

    def resolve(self, importer: str, specifier: str) -> str | None:
        return self.resolve_path(PurePosixPath(importer).parent / specifier) if specifier.startswith(".") else None

    def resolve_path(self, path: PurePosixPath) -> str | None:
        base = normalized(path)
        suffix = PurePosixPath(base).suffix
        stems = [base]
        if suffix in {".js", ".jsx", ".mjs", ".cjs"}:
            stems = [base.removesuffix(suffix) + ending for ending in _SUFFIXES] + stems
        elif not suffix:
            stems += [base + ending for ending in _SUFFIXES]
            stems += [f"{base}/index{ending}" for ending in _SUFFIXES]
        return next((stem for stem in stems if stem in self.files), None)
