from __future__ import annotations

import ast
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import schema_types

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator, Mapping, Sequence
    from pathlib import Path

    from blueprint.schema_types import Place

_DECORATORS = frozenset(
    {"read", "write", "tool", "command", "callback", "group", "resource", "prompt", "get", "post", "put", "patch", "delete"}
)
_REGISTERING = frozenset({"Cli", "VerbCli", "GroupedCli", "build_cli", "tool", "include"})


@dataclass(frozen=True)
class Text:
    path: str
    name: str
    line: int
    end: int
    value: str


@dataclass(frozen=True)
class Consumption:
    texts: tuple[Text, ...]
    consumed: frozenset[Place]
    unread: frozenset[str]

    def protects(self, path: str, line: int) -> bool:
        return any(t.path == path and t.line <= line <= t.end and (path, t.line) in self.places for t in self.texts)

    def unfixable(self, files: Sequence[str]) -> tuple[str, ...]:
        paths = frozenset(path for path, _ in self.places)
        return ("--extend-unfixable", "D") if paths.intersection(files) else ()

    @property
    def places(self) -> frozenset[Place]:
        return self.consumed


def _name(node: ast.AST, aliases: Mapping[str, str]) -> str:
    if isinstance(node, ast.Call):
        return _name(node.func, aliases)
    if isinstance(node, ast.Subscript):
        return _name(node.value, aliases)
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value, aliases)}.{node.attr}"
    return ""


def _aliases(tree: ast.Module, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    module = path.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            out[node.name] = f"{module}.{node.name}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update((a.asname or a.name.partition(".")[0], a.name if a.asname else a.name.partition(".")[0]) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.update((a.asname or a.name, f"{node.module or ''}.{a.name}".lstrip(".")) for a in node.names)
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Name | ast.Attribute):
            value = _name(node.value, out)
            if value:
                out.update((t.id, value) for t in node.targets if isinstance(t, ast.Name))
    return out


def _docstring_texts(path: str, tree: ast.Module) -> tuple[Text, ...]:
    module = path.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
    out: list[Text] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and ast.get_docstring(node) is not None:
            first = node.body[0]
            name = module if isinstance(node, ast.Module) else f"{module}.{node.name}"
            out.append(Text(path, name, first.lineno, first.end_lineno or first.lineno, ast.get_docstring(node, clean=False) or ""))
        if isinstance(node, ast.ClassDef):
            for previous, part in zip(node.body, node.body[1:], strict=False):
                if (
                    isinstance(previous, ast.AnnAssign | ast.Assign)
                    and isinstance(part, ast.Expr)
                    and isinstance(part.value, ast.Constant)
                    and isinstance(part.value.value, str)
                ):
                    out.append(Text(path, f"{module}.{node.name}.*", part.lineno, part.end_lineno or part.lineno, part.value.value))
    return tuple(out)


def _source_trees(sources: Mapping[str, bytes]) -> tuple[dict[str, ast.Module], set[str]]:
    trees: dict[str, ast.Module] = {}
    unread: set[str] = set()
    for path, data in sources.items():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                trees[path] = ast.parse(data)
        except (SyntaxError, ValueError):
            unread.add(path)
    return trees, unread


def _references(node: ast.expr) -> Iterator[ast.expr]:
    if isinstance(node, ast.Name | ast.Attribute):
        yield node
    elif isinstance(node, ast.Dict):
        for value in node.values:
            yield from _references(value)
    elif isinstance(node, ast.List | ast.Tuple | ast.Set):
        for value in node.elts:
            yield from _references(value)


def _model_config(node: ast.ClassDef) -> ast.expr | None:
    for part in node.body:
        if isinstance(part, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "model_config" for t in part.targets):
            return part.value
        if isinstance(part, ast.AnnAssign) and isinstance(part.target, ast.Name) and part.target.id == "model_config":
            return part.value
    return None


def _attribute_setting(node: ast.ClassDef) -> bool | None:
    settings = list(node.keywords)
    config = _model_config(node)
    if isinstance(config, ast.Call):
        settings += config.keywords
    elif isinstance(config, ast.Dict):
        settings += [
            ast.keyword(arg=k.value, value=v)
            for k, v in zip(config.keys, config.values, strict=True)
            if isinstance(k, ast.Constant) and isinstance(k.value, str)
        ]
    for setting in settings:
        if setting.arg == "use_attribute_docstrings" and isinstance(setting.value, ast.Constant) and isinstance(setting.value.value, bool):
            return setting.value.value
    return None


class _Readers:
    def __init__(self, texts: tuple[Text, ...]) -> None:
        self.texts = texts
        self.consumed: set[Place] = set()

    def protect(self, name: str) -> None:
        if not name or ("." not in name and not any(t.name == name for t in self.texts)):
            return
        matches = [t for t in self.texts if t.name == name or t.name.endswith(f".{name}")]
        if len({t.name for t in matches}) == 1:
            self.consumed.update((t.path, t.line) for t in matches)

    def reader(self, node: ast.expr, aliases: Mapping[str, str]) -> None:
        if isinstance(node, ast.Name | ast.Attribute):
            self.protect(_name(node, aliases))

    def call(self, node: ast.Call, aliases: Mapping[str, str]) -> None:
        name = _name(node.func, aliases).rsplit(".", 1)[-1]
        if node.args and (
            name in {"getdoc", "help", "render_doc"}
            or (name == "getattr" and any(isinstance(a, ast.Constant) and a.value == "__doc__" for a in node.args[1:]))
        ):
            self.reader(node.args[0], aliases)
        if name in _REGISTERING:
            for arg in (*node.args, *(k.value for k in node.keywords)):
                for reference in _references(arg):
                    self.protect(_name(reference, aliases))

    def declaration(self, path: str, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef, aliases: Mapping[str, str]) -> None:
        name = f"{path.removesuffix('.py').replace('/', '.').removesuffix('.__init__')}.{node.name}"
        for decorator in node.decorator_list:
            tail = _name(decorator, aliases).rsplit(".", 1)[-1]
            if tail in _DECORATORS:
                self.protect(name)
        if isinstance(node, ast.ClassDef):
            bases = {_name(b, aliases).rsplit(".", 1)[-1] for b in node.bases}
            if bases & {"BaseModel", "BaseSettings"}:
                self.protect(name)
                if _attribute_setting(node) is True:
                    self.protect(f"{name}.*")

    def lookup(self, node: ast.Subscript, aliases: Mapping[str, str]) -> None:
        if not (isinstance(node.slice, ast.Constant) and node.slice.value == "__doc__"):
            return
        value = node.value
        if isinstance(value, ast.Call) and _name(value.func, aliases) == "vars" and value.args:
            self.reader(value.args[0], aliases)

    def walk(self, path: str, tree: ast.Module) -> None:
        aliases = _aliases(tree, path)
        for node in ast.walk(tree):
            match node:
                case ast.Attribute(attr="__doc__", ctx=ast.Load()):
                    self.reader(node.value, aliases)
                case ast.Name(id="__doc__", ctx=ast.Load()):
                    self.protect(path.removesuffix(".py").replace("/", ".").removesuffix(".__init__"))
                case ast.ImportFrom():
                    if any(a.name == "__doc__" for a in node.names):
                        self.protect(node.module or "")
                case ast.Call():
                    self.call(node, aliases)
                case ast.Subscript():
                    self.lookup(node, aliases)
                case ast.ClassDef() | ast.FunctionDef() | ast.AsyncFunctionDef():
                    self.declaration(path, node, aliases)
                case _:
                    continue


def analyze(sources: Mapping[str, bytes], *, published: frozenset[Place] | None = None) -> Consumption:
    trees, unread = _source_trees(sources)
    texts = tuple(t for path, tree in trees.items() for t in _docstring_texts(path, tree))
    readers = _Readers(texts)
    for path, tree in trees.items():
        readers.walk(path, tree)
    if published is None:
        published, _, _ = schema_types.docstrings_of(sources)
    readers.consumed.update(published)
    return Consumption(texts, frozenset(readers.consumed), frozenset(unread))


def _values(path: str, data: bytes) -> tuple[tuple[str, str], ...]:
    return tuple((t.name, t.value) for t in _docstring_texts(path, ast.parse(data)))


@contextmanager
def preserve(repo: Path, files: Sequence[str], read: Consumption) -> Generator[None]:
    paths = {t.path for t in read.texts if (t.path, t.line) in read.places}
    before = {rel: (repo / rel).read_bytes() for rel in files if rel in paths}
    try:
        yield
    finally:
        refused: list[str] = []
        for rel, data in before.items():
            try:
                after = (repo / rel).read_bytes()
                same = data == after or _values(rel, data) == _values(rel, after)
            except (OSError, SyntaxError, ValueError):
                same = False
            if not same:
                (repo / rel).write_bytes(data)
                refused.append(rel)
        if refused:
            message = "fix refused and restored files whose consumed docstrings changed: " + ", ".join(refused)
            raise ValueError(message)
