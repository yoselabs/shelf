from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.model_walk import as_strs as strings
from blueprint.model_walk import as_tables
from blueprint.model_walk import toml_table as as_table

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

_JSONC = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)
_TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|[\w$]+|[^\s]""", re.DOTALL)
_REFERENCE = re.compile(r"""^\s*///\s*<reference\s+path=["']([^"']+)["']""", re.MULTILINE)
SUFFIXES = (".ts", ".tsx", ".cts", ".mts")
JS_SUFFIXES = (".js", ".jsx", ".cjs", ".mjs")
RULE = "typescript:unchecked"
RECORD = ".config/typescript-programs.json"


def joined(folder: str, path: str) -> str:
    return posixpath.normpath(posixpath.join(folder, path))


def parsed(text: str) -> dict[str, object]:
    bare = _JSONC.sub(lambda m: m[0] if m[0].startswith('"') else "", text)
    return as_table(json.loads(re.sub(r",(\s*[}\]])", r"\1", bare)))


def specifiers(text: str) -> list[str]:
    tokens = [t for t in _TOKEN.findall(text) if not t.startswith(("//", "/*"))]
    out = _REFERENCE.findall(text)
    for index, token in enumerate(tokens[:-1]):
        following = tokens[index + 1 : index + 3]
        if token in {"import", "require"} and following[:1] == ["("]:
            following = following[1:]
        if token in {"from", "import", "require"} and following and following[0].startswith(('"', "'")):
            out.append(following[0][1:-1])
    return out


@dataclass(frozen=True)
class Config:
    paths: dict[str, tuple[str, ...]]
    options: dict[str, object]
    references: tuple[str, ...]

    @property
    def suffixes(self) -> tuple[str, ...]:
        return (*SUFFIXES, *JS_SUFFIXES) if self.options.get("checkJs") else SUFFIXES


class Programs:
    def __init__(self, names: Iterable[str], read: Callable[[str], str | None], matches: Callable[[str, str], bool]) -> None:
        self.names = set(names)
        self.read = read
        self.matches = matches
        self.configs: dict[str, Config] = {}

    def config_path(self, path: str) -> str:
        path = posixpath.normpath(path)
        if path in self.names or path.endswith(".json"):
            return path
        return path + ".json" if path + ".json" in self.names else joined(path, "tsconfig.json")

    def config(self, path: str, seen: frozenset[str] = frozenset()) -> Config:
        if path in self.configs:
            return self.configs[path]
        if path in seen:
            message = f"{path}: cyclic TypeScript extends"
            raise ValueError(message)
        text = self.read(path)
        if text is None:
            message = f"{path}: cannot read the checked TypeScript config"
            raise ValueError(message)
        try:
            data = parsed(text)
        except ValueError as exc:
            message = f"{path}: {exc}"
            raise ValueError(message) from exc
        folder = posixpath.dirname(path)
        paths: dict[str, tuple[str, ...]] = {}
        options: dict[str, object] = {}
        bases = data.get("extends")
        for base in [bases] if isinstance(bases, str) else strings(bases):
            target = self.extended(folder, base)
            inherited = self.config(target, seen | {path})
            paths.update(inherited.paths)
            options.update(inherited.options)
        for key in ("include", "exclude", "files"):
            if key in data:
                paths[key] = tuple(joined(folder, p) for p in strings(data[key]))
        options = _compiler_options(folder, options, as_table(data.get("compilerOptions")))
        refs = tuple(
            self.config_path(joined(folder, target))
            for ref in as_tables(data.get("references"))
            if isinstance(target := ref.get("path"), str)
        )
        result = Config(paths, options, refs)
        self.configs[path] = result
        return result

    def extended(self, folder: str, base: str) -> str:
        if base.startswith("."):
            return self.config_path(joined(folder, base))
        candidates = [joined(parent, "node_modules/" + base) for parent in _parents(folder)]
        if target := next((self.config_path(c) for c in candidates if self.read(self.config_path(c)) is not None), ""):
            return target
        message = f"{folder}: cannot resolve TypeScript extends {base}"
        raise ValueError(message)

    def checked(self, path: str, *, build: bool, resolve: bool, seen: frozenset[str] = frozenset()) -> set[str]:
        path = self.config_path(path)
        if path in seen:
            return set()
        config = self.config(path)
        covered = set[str]()
        if not config.options.get("noCheck"):
            paths = config.paths
            include = paths.get("include", () if "files" in paths else (joined(posixpath.dirname(path), "**/*"),))
            exclude = paths.get("exclude", (str(config.options.get("outDir", "node_modules")),))
            covered = set(paths.get("files", ())) & self.names
            covered |= {
                name
                for name in self.names
                if name.endswith(config.suffixes)
                and not {"node_modules", "bower_components", "jspm_packages"}.intersection(name.split("/"))
                and any(self.matches(p, name) for p in include)
                and not any(self.matches(p, name) for p in exclude)
            }
            if resolve and not config.options.get("noResolve"):
                covered = self.imports(covered, config)
            if not config.options.get("checkJs"):
                covered = {name for name in covered if not name.endswith(JS_SUFFIXES)}
        if build:
            for ref in config.references:
                covered |= self.checked(ref, build=True, resolve=resolve, seen=seen | {path})
        return covered

    def imports(self, roots: set[str], config: Config | None = None) -> set[str]:
        covered, queue = set(roots), list(roots)
        while queue:
            source = queue.pop()
            text = self.read(source) or ""
            for specifier in specifiers(text):
                resolved = self.resolved(source, specifier, config)
                if resolved is not None and resolved not in covered:
                    covered.add(resolved)
                    queue.append(resolved)
        return covered

    def resolved(self, source: str, specifier: str, config: Config | None) -> str | None:
        options = config.options if config else dict[str, object]()
        targets = [joined(posixpath.dirname(source), specifier)] if specifier.startswith(".") else _path_alias_targets(specifier, options)
        for target in targets:
            stem, suffix = posixpath.splitext(target)
            endings = (".ts", ".tsx", ".d.ts")
            substitutes = {".js": endings, ".jsx": endings, ".cjs": (".cts", ".d.cts"), ".mjs": (".mts", ".d.mts")}
            candidates = [*(target + ext for ext in endings), *(target + "/index" + ext for ext in endings), target]
            if suffix in substitutes:
                candidates = [stem + ext for ext in substitutes[suffix]]
            if resolved := next((p for p in candidates if p in self.names), None):
                return resolved
        return None


def _path_alias_targets(specifier: str, options: dict[str, object]) -> list[str]:
    base = str(options.get("baseUrl", options.get("pathsOrigin", ".")))
    for pattern, values in as_table(options.get("paths")).items():
        before, wildcard, after = pattern.partition("*")
        if specifier == pattern or (wildcard and specifier.startswith(before) and specifier.endswith(after)):
            middle = specifier[len(before) : len(specifier) - len(after) if after else None]
            return [joined(base, value.replace("*", middle)) for value in strings(values)]
    return [joined(base, specifier)] if "baseUrl" in options else []


def _compiler_options(folder: str, inherited: dict[str, object], own: dict[str, object]) -> dict[str, object]:
    options = inherited | own
    for key in ("outDir", "baseUrl"):
        if key in own:
            options[key] = joined(folder, str(own[key]))
    if "paths" in own:
        options["pathsOrigin"] = folder
    return options


def _parents(folder: str) -> list[str]:
    result = [folder]
    while folder and folder != ".":
        folder = posixpath.dirname(folder)
        result.append(folder)
    return result
