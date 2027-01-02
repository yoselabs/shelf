from __future__ import annotations

import ast
import json
import posixpath
import shutil
import tempfile
import tomllib
import warnings
from collections import Counter
from inspect import cleandoc
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files, comment_ban, comment_sources, config, floor, generated, hidden_files, schema_types, stack_descriptions
from blueprint.config_at import files_under, reaches, read_jsonc
from blueprint.floor import replaced
from blueprint.model_walk import as_list, toml_table
from blueprint.names import canonical_name
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.stacks.node.tools import node_commands

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

_TIMEOUT = 1800.0
_SCHEMA_LIBRARY = "pydantic"
_GROUP_RULE = "py-group-needs-description"
_SCHEMA_RULE = "py-schema-docstring"


def _python_texts(repo: Path) -> dict[str, str]:
    files = code_files.listed(repo, code_files.PYTHON) or []
    return {
        rel: (repo / rel).read_text(encoding="utf-8", errors="surrogateescape")
        for rel in code_files.authored(files, repo)
        if (repo / rel).is_file()
    }


def _trees(sources: Mapping[str, str]) -> dict[str, ast.Module]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return {rel: ast.parse(text, filename=rel) for rel, text in sources.items()}


def _classes(trees: Mapping[str, ast.Module]) -> Iterator[tuple[str, ast.ClassDef]]:
    return ((rel, node) for rel, tree in trees.items() for node in ast.walk(tree) if isinstance(node, ast.ClassDef))


def _offset(data: bytes, line: int, column: int) -> int:
    return sum(len(part) for part in data.splitlines(keepends=True)[: line - 1]) + column


def _describe_groups(repo: Path) -> list[str]:
    hits = [h for h in comment_ban.scan(repo, comment_sources.code(repo), records_published=True) if h.rule == _GROUP_RULE]
    if not hits:
        return []
    trees = _trees(_python_texts(repo))
    texts = {node.name: ast.get_docstring(node) for _, node in _classes(trees)}
    named = Counter(node.name for _, node in _classes(trees))
    touched: set[str] = set()
    for hit in sorted(hits, key=lambda h: (h.path, -h.line)):
        path = repo / hit.path
        data = path.read_bytes()
        calls = [n for n in ast.walk(ast.parse(data)) if isinstance(n, ast.Call) and n.lineno == hit.line and n.args]
        for call in (c for c in calls if schema_types.last_name(c.func) == "include"):
            name = schema_types.last_name(call.args[0])
            if named[name] != 1 or not (said := texts.get(name)):
                continue
            at = _offset(data, call.end_lineno or call.lineno, call.end_col_offset or 0) - 1
            before = data[:at].rstrip()
            comma = b"" if before.endswith(b",") else b","
            path.write_bytes(before + comma + f" description={json.dumps(said, ensure_ascii=False)}".encode() + data[at:])
            touched.add(hit.path)
            break
    return sorted(touched)


def _declares(repo: Path, library: str) -> bool:
    manifest = config.manifest(repo)
    if not manifest.is_file():
        return False
    project = toml_table(tomllib.loads(manifest.read_text(encoding="utf-8")), "project")
    listed = project.get("dependencies")
    names = [str(d) for d in as_list(listed)]
    return any(
        canonical_name(name.split("[")[0].split(">")[0].split("=")[0].split("<")[0].split("~")[0].strip()) == library for name in names
    )


def _movable(node: ast.ClassDef, subclassed: frozenset[str]) -> bool:
    record = "dataclass" in map(schema_types.last_name, node.decorator_list)
    mapping = [schema_types.last_name(b) for b in node.bases] == ["TypedDict"]
    configured = "with_config" in map(schema_types.last_name, node.decorator_list) or any(
        isinstance(t, ast.Name) and t.id == "__pydantic_config__"
        for part in node.body
        if isinstance(part, ast.Assign)
        for t in part.targets
    )
    return (record or mapping) and node.name not in subclassed and not configured


def _with_import(text: str) -> str:
    line = f"from {_SCHEMA_LIBRARY} import ConfigDict, with_config\n"
    imports = [n for n in ast.parse(text).body if isinstance(n, ast.Import | ast.ImportFrom)]
    lines = text.splitlines(keepends=True)
    at = (imports[-1].end_lineno or 0) if imports else 0
    return "".join((*lines[:at], line, *lines[at:]))


def _moved(text: str, node: ast.ClassDef) -> str:
    lines = text.splitlines(keepends=True)
    doc = node.body[0]
    said = cleandoc(ast.get_docstring(node, clean=False) or "")
    pad = " " * doc.col_offset
    lines[doc.lineno - 1 : doc.end_lineno] = [f"{pad}pass\n"] if len(node.body) == 1 else []
    first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
    value = json.dumps(said, ensure_ascii=False)
    decorator = f'{" " * node.col_offset}@with_config(ConfigDict(json_schema_extra={{"description": {value}}}))\n'
    lines.insert(first - 1, decorator)
    return "".join(lines)


def move_schema_docstrings(repo: Path) -> list[str]:
    if not _declares(repo, _SCHEMA_LIBRARY):
        return []
    hits = [h for h in comment_ban.scan(repo, comment_sources.code(repo), records_published=True) if h.rule == _SCHEMA_RULE]
    if not hits:
        return []
    sources = _python_texts(repo)
    trees = _trees(sources)
    if any(isinstance(n, ast.Attribute) and n.attr == "__doc__" for t in trees.values() for n in ast.walk(t)):
        return []
    subclassed = frozenset(schema_types.last_name(b) for _, node in _classes(trees) for b in node.bases)
    touched = []
    for rel in sorted({h.path for h in hits} & trees.keys()):
        lines = {h.line for h in hits if h.path == rel}
        found = [
            node
            for node in ast.walk(trees[rel])
            if isinstance(node, ast.ClassDef) and node.body[0].lineno in lines and _movable(node, subclassed)
        ]
        if not found:
            continue
        text = sources[rel]
        for node in sorted(found, key=lambda n: -n.lineno):
            text = _moved(text, node)
        (repo / rel).write_text(_with_import(text), encoding="utf-8", errors="surrogateescape")
        touched.append(rel)
    return touched


def protected(repo: Path) -> dict[str, bytes]:
    hidden = [h.subject for h in hidden_files.found(repo)]
    tracked = stream_proc.completed_text(["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
    paths = [rel for rel in tracked.stdout.split("\0") if rel]
    samples = set(paths) - set(code_files.laid_out(paths, repo))
    return {rel: (repo / rel).read_bytes() for rel in paths if (repo / rel).is_file() and (rel in samples or rel in hidden)}


def restore(repo: Path, held: Mapping[str, bytes]) -> list[str]:
    changed = [rel for rel, data in held.items() if not (repo / rel).is_file() or (repo / rel).read_bytes() != data]
    for rel in changed:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(held[rel])
    return changed


def _read_or_empty(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _biome_configs(repo: Path) -> set[str]:
    folders = [part.folder for part in stack_descriptions.parts(repo, node_commands.LANGUAGE)]
    return {name for folder in folders for name in files_under(repo, folder, biome_tool.FILES)} | {
        (parent / name).as_posix()
        for folder in folders
        for parent in (Path(folder), *Path(folder).parents)
        for name in biome_tool.FILES
        if (repo / parent / name).is_file()
    }


def lift_exclusions(repo: Path) -> list[str]:
    allow = (
        toml_table(tomllib.loads((repo / hidden_files.ALLOW_FILE).read_text(encoding="utf-8")), "allow")
        if (repo / hidden_files.ALLOW_FILE).is_file()
        else {}
    )
    made = code_files.built(repo)
    declared: tuple[str, ...] = ()
    if config.manifest(repo).is_file():
        declared = tuple(o.rstrip("/") for g in config.tool(repo)[0].gate.generated for o in g.outputs)
        made = (*made, *declared)
    written = []
    for name in sorted(_biome_configs(repo)):
        if node_commands.MODULES in name.split("/") or floor.under(name, made):
            continue
        path = repo / name
        folder = posixpath.dirname(name) or "."
        before = path.read_text(encoding="utf-8")
        includes = [str(p) for p in as_list(toml_table(read_jsonc(path), "files").get("includes", ["**"]))]
        kept = []
        for entry in includes:
            subject = posixpath.normpath(posixpath.join(folder, entry.lstrip("!")))
            lift = any(hidden_files.allowed(key, subject) for key in allow) or any(reaches(subject, output) for output in made)
            if not entry.startswith("!") or not lift or floor.under(subject, (*made, ".beads", "**/.beads")):
                kept.append(entry)
        for output in made:
            if folder == "." or floor.under(output, (folder,)):
                exclusion = f"!!{posixpath.relpath(output, folder)}/**"
                excluded = output in declared and any(
                    entry.startswith("!") and reaches(posixpath.normpath(posixpath.join(folder, entry.lstrip("!"))), output)
                    for entry in kept
                )
                if exclusion not in kept and not excluded:
                    kept.append(exclusion)
        text = replaced.json_with(before, "files.includes", kept) if kept != includes else before
        if text != before:
            path.write_text(text, encoding="utf-8")
            written.append(name)
    return written


def drop_dead_entries(repo: Path) -> list[str]:
    path = repo / hidden_files.ALLOW_FILE
    text = _read_or_empty(path)
    allow = toml_table(tomllib.loads(text), "allow")
    subjects = [h.subject for h in hidden_files.found(repo)]
    dead = {key for key in allow if not any(hidden_files.allowed(key, subject) for subject in subjects)}
    if not dead:
        return []
    cut = replaced.toml_without(text, [f"allow.{key}" for key in sorted(dead)])
    if set(toml_table(tomllib.loads(cut), "allow")) != set(allow) - dead:
        return []
    path.write_text(cut, encoding="utf-8")
    return [hidden_files.ALLOW_FILE]


def regenerate(repo: Path) -> list[str]:
    if not config.manifest(repo).is_file():
        return []
    written: list[str] = []
    for entry in config.tool(repo)[0].gate.generated:
        with tempfile.TemporaryDirectory(prefix="adopted-") as tmp:
            built = Path(tmp)
            command = entry.command.replace("{out}", str(built))
            done = stream_proc.completed(["sh", "-c", command], cwd=repo, capture_output=True, check=False, timeout=_TIMEOUT)
            if done.returncode != 0:
                continue
            for line in generated.differences(repo, built, list(entry.outputs)):
                rel = line.rsplit(": ", 1)[0]
                if not code_files.authored([rel], repo):
                    continue
                if (built / rel).is_file():
                    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(built / rel, repo / rel)
                else:
                    (repo / rel).unlink()
                written.append(rel)
    return written


def describe_and_move(repo: Path) -> list[str]:
    return [*_describe_groups(repo), *move_schema_docstrings(repo)]
