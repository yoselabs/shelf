"""Generate mutmut mutants on a copy of the checkout and say which original lines each one changes.

mutmut and libcst are not dependencies of this package: they are the `mutmut` extra, imported where used.
"""

from __future__ import annotations

import ast
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from mutation_prune.runs import run_logged

if TYPE_CHECKING:
    from collections.abc import Sequence

    from mutation_prune.config import PruneConfig, Workspace

_GEN = r"""
import json, sys
from pathlib import Path
from mutmut.state import state
from mutmut.utils.file_utils import copy_also_copy_files, copy_src_dir
from mutmut.__main__ import create_mutants
lines = json.load(open(sys.argv[1]))
state()._covered_lines = {str((Path("mutants") / f).absolute()): set(v) for f, v in lines.items()}
state()._excluded_lines = {}
copy_src_dir()
copy_also_copy_files()
s = create_mutants(int(sys.argv[2]))
print("generated", s.mutated, "files mutated", s.ignored, "ignored")
"""


@dataclass(frozen=True)
class MutantInfo:
    file: str
    lines: list[int]
    diff: str


def sync_tree(root: Path, dst: Path, *, git_timeout: float) -> None:
    """dst becomes a copy of the checkout (its tracked and unignored files), keeping dst/mutants."""
    dst.mkdir(parents=True, exist_ok=True)
    for p in sorted(dst.iterdir()):
        if p.name == "mutants":
            continue
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    listing = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    listed = subprocess.run(listing, cwd=root, capture_output=True, check=True, timeout=git_timeout).stdout
    for rel in sorted({f for f in listed.decode().split("\0") if f}):
        src = root / rel
        if rel.split("/", 1)[0] == "mutants" or not (src.exists() or src.is_symlink()):
            continue
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst / rel, follow_symlinks=False)


def toml_list(xs: list[str] | tuple[str, ...]) -> str:
    return "[" + ", ".join(json.dumps(x) for x in xs) + "]"


def mutmut_section(cfg: PruneConfig, only_mutate: list[str]) -> str:
    return f"""
[tool.mutmut]
source_paths = [{json.dumps(cfg.source_parent)}]
only_mutate = {toml_list(only_mutate)}
mutate_only_covered_lines = true
also_copy = {toml_list(cfg.also_copy)}
"""


def generate(cfg: PruneConfig, ws: Workspace, domain: str, covered: dict[str, list[int]], logdir: Path) -> None:
    """Mutants on the domain's modules, on the lines the tests cover."""
    sync_tree(cfg.root, ws.tree, git_timeout=cfg.git_timeout)
    shutil.rmtree(ws.mutants, ignore_errors=True)
    base = (cfg.root / "pyproject.toml").read_text(encoding="utf-8")
    # The suite's coverage settings would measure the original tree, not the mutants.
    base = re.sub(r"(?ms)^\[tool\.coverage\.run\]\n.*?(?=^\[)", "", base)
    (ws.tree / "pyproject.toml").write_text(base + mutmut_section(cfg, cfg.domains.modules(cfg.source, domain)), encoding="utf-8")
    covered_file = ws.dom / "a" / "covered.json"
    covered_file.write_text(json.dumps(covered), encoding="utf-8")
    rc = run_logged(
        [sys.executable, "-c", _GEN, str(covered_file), str(cfg.workers)], ws.tree, cfg.env, logdir / "generate.log", cfg.suite_timeout
    )
    if rc != 0:
        msg = f"generate failed (exit {rc}); see {logdir / 'generate.log'}"
        raise RuntimeError(msg)


def mutants_and_lines(ws: Workspace) -> dict[str, MutantInfo]:
    """Every mutant: its source file, the original lines it changes, and its diff."""
    import libcst as cst  # noqa: PLC0415  # type: ignore[missing-import]  # reason: the optional `mutmut` extra

    previous = Path.cwd()
    os.chdir(ws.tree)  # mutmut resolves its paths against the working directory
    try:
        from mutmut.mutation.diff_apply import get_diff_for_mutant, read_functions_from_index  # noqa: PLC0415  # type: ignore[missing-import]  # reason: the optional `mutmut` extra
        from mutmut.utils.format_utils import orig_function_and_class_names_from_key  # noqa: PLC0415  # type: ignore[missing-import]  # reason: the optional `mutmut` extra

        out: dict[str, MutantInfo] = {}
        for meta in sorted(ws.mutants.rglob("*.py.meta")):
            names = list(json.loads(meta.read_text(encoding="utf-8")).get("exit_code_by_key", {}))
            if not names:
                continue
            path = str(meta.relative_to(ws.mutants))[: -len(".meta")]
            orig_src = (ws.tree / path).read_text(encoding="utf-8")
            orig_lines = orig_src.split("\n")
            module = cst.parse_module(orig_src)
            stmt_spans = statement_spans(orig_src)
            for name in names:
                fname, cname = orig_function_and_class_names_from_key(name)
                target = _find_def(module, fname.rpartition(".")[-1], cname)
                fns = read_functions_from_index(name, path)
                if target is None or fns is None:
                    out[name] = MutantInfo(path, [], name)
                    continue
                mutated = module.deep_replace(target, fns[1].with_changes(name=cst.Name(target.name.value))).code.split("\n")
                changed: set[int] = set()
                for op, i1, i2, _, _ in difflib.SequenceMatcher(a=orig_lines, b=mutated, autojunk=False).get_opcodes():
                    if op in ("replace", "delete"):
                        changed |= set(range(i1 + 1, i2 + 1))
                    elif op == "insert":
                        changed.add(max(i1, 1))
                lines: set[int] = set()
                for ln in changed:
                    lines |= stmt_spans.get(ln, {ln})
                out[name] = MutantInfo(path, sorted(lines), get_diff_for_mutant(name, path=path))
        return out
    finally:
        os.chdir(previous)


class _LibcstName(Protocol):
    value: str


class _LibcstFunctionDef(Protocol):
    """The slice of ``libcst.FunctionDef`` this module reads (libcst is an optional extra, unstubbed here)."""

    name: _LibcstName


class _LibcstBlock(Protocol):
    body: Sequence[object]


class _LibcstClassDef(Protocol):
    name: _LibcstName
    body: object


class _LibcstModule(Protocol):
    body: Sequence[object]


def _find_def(module: _LibcstModule, fname: str, cname: str | None) -> _LibcstFunctionDef | None:
    import libcst as cst  # noqa: PLC0415  # type: ignore[missing-import]  # reason: the optional `mutmut` extra

    for child in module.body:
        if cname is None and isinstance(child, cst.FunctionDef):
            fn = cast("_LibcstFunctionDef", child)
            if fn.name.value == fname:
                return fn
        if cname is not None and isinstance(child, cst.ClassDef):
            cls = cast("_LibcstClassDef", child)
            if cls.name.value == cname and isinstance(cls.body, cst.IndentedBlock):
                for m in cast("_LibcstBlock", cls.body).body:
                    if isinstance(m, cst.FunctionDef) and cast("_LibcstFunctionDef", m).name.value == fname:
                        return cast("_LibcstFunctionDef", m)
    return None


def statement_spans(src: str) -> dict[int, set[int]]:
    """For each line, the lines of the innermost statement holding it (a compound statement's
    header only). Coverage records some lines of a multi-line statement, not all of them."""
    spans: dict[int, set[int]] = {}

    def visit(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.stmt):
                end = child.end_lineno or child.lineno
                body = getattr(child, "body", None)
                if isinstance(body, list) and body and isinstance(body[0], ast.stmt):
                    end = max(child.lineno, body[0].lineno - 1)
                span = set(range(child.lineno, end + 1))
                for ln in span:
                    spans[ln] = span
            visit(child)

    visit(ast.parse(src))
    return spans
