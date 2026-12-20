"""`layout.service-structure`: each service has the shape its stack expects, and no folder or file outgrows its cap (ADR 0043).

A service is a `[[module]]` path or a detected code base (the repo root counts: path "."). Python keeps its package under `src/<pkg>/`
with tests beside `src/`, never inside the shipped package; node keeps its source under `src/`, tests in `tests/` or beside the source.
A folder over 25 code files fails; a code file over 500 lines warns (a notice), over 800 fails. A uv workspace root is no service: its
members are libraries, which this row leaves alone.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from blueprint.concerns.layout.layout import code_bases
from blueprint.model import Context, Finding, FixedBy, check, failing, not_applicable, passing, toml_table, walk
from blueprint.profile import load_state

_ID = "layout.service-structure"
_STATEMENT = "each service has its stack's layout (python: src/<pkg>/, tests beside it; node: src/); a folder holds at most 25 files"
FOLDER_FILES = 25
FILE_WARN = 500
FILE_FAIL = 800
_CODE = {".py": "python", ".ts": "node", ".tsx": "node", ".js": "node", ".jsx": "node", ".mjs": "node", ".cjs": "node", ".vue": "node"}
_SIZED = (*_CODE, ".css", ".scss", ".svelte")
# Data a service ships or tests with, never its code: a flat folder of fixtures is no missing boundary.
_DATA = frozenset({"fixtures", "testdata", "vendor", "__snapshots__", "migrations"})
_NODE_TESTS = frozenset({"tests", "test", "e2e", "__tests__"})
_NODE_OUTSIDE = _NODE_TESTS | {"scripts", "public", "docs", "tools", "bin", "config"}
_SHOWN = 3


def _kind(stack: str) -> str:
    return "node" if stack.startswith("node") else "python"


def _workspace(ctx: Context, path: str) -> bool:
    """A uv workspace root: the members carry the code, the root only the lock."""
    return "workspace" in toml_table(ctx.toml(_join(path, "pyproject.toml")), "tool", "uv")


def services(ctx: Context) -> dict[str, str]:
    """`{path: kind}` of every service: a declared `[[module]]` first, then each detected code base ("." is the repo root)."""
    found = {m.path: m.stack for m in load_state(ctx.repo, ctx.today).modules}
    for stack, folder in code_bases(ctx.profile):
        found.setdefault(folder, _kind(stack))
    return {path: kind for path, kind in sorted(found.items()) if not (kind == "python" and _workspace(ctx, path))}


def _relative_to_service(rel: str, path: str) -> str | None:
    """`rel` relative to the service `path`, or None when it is outside it."""
    if path == ".":
        return rel
    return rel.removeprefix(f"{path}/") if rel.startswith(f"{path}/") else None


def _join(path: str, rest: str) -> str:
    return rest if path == "." else f"{path}/{rest}"


def _python_layout(path: str, inside: list[str]) -> list[str]:
    """Problems with a python service's layout; `inside` are its files relative to it."""
    problems: list[str] = []
    packages = sorted({PurePosixPath(f).parts[0] for f in inside if f.endswith("/__init__.py") and f.count("/") == 1})
    problems += [
        f"package {_join(path, pkg)}/ sits beside pyproject.toml, not under {_join(path, 'src')}/"
        for pkg in packages
        if pkg not in {"tests", "test", "docs", "scripts"}
    ]
    for f in inside:
        parts = PurePosixPath(f).parts
        if len(parts) > 3 and parts[0] == "src" and (set(parts[2:-1]) & {"tests", "test"} or parts[-1].startswith("test_")):
            where = _join(path, "/".join(parts[:-1]))
            problems.append(f"tests inside the shipped package: {where}/ (put them in {_join(path, 'tests')}/)")
            break
    return problems


def _node_strays(inside: list[str]) -> list[str]:
    """The code files of a node service that sit outside `src/` and the folders a service keeps beside it (service-relative)."""
    return [
        f
        for f in inside
        if Path(f).suffix in _CODE
        and PurePosixPath(f).parts[0] not in {"src", *_NODE_OUTSIDE}
        and ".config." not in f
        and not PurePosixPath(f).name.startswith(".")  # a tool's dotfile config (.dependency-cruiser.cjs) is not source
        and not f.endswith(".d.ts")
        and ".test." not in f
        and ".spec." not in f
    ]


def _node_layout(path: str, inside: list[str]) -> list[str]:
    """Problems with a node service's layout."""
    stray = _node_strays(inside)
    problems = [f"{_join(path, f)} sits outside {_join(path, 'src')}/" for f in stray[:_SHOWN]]
    loose_tests = [f for f in inside if "/" not in f and (".test." in f or ".spec." in f)]
    return problems + [
        f"{_join(path, f)}: tests belong in {_join(path, 'tests')}/ or beside the source in src/" for f in loose_tests[:_SHOWN]
    ]


def _caps(ctx: Context, path: str, inside: list[str]) -> list[str]:
    """Folder and file caps over the service's code files; a 500-line file is a notice."""
    problems: list[str] = []
    folders: dict[str, int] = {}
    for f in inside:
        if Path(f).suffix in _SIZED and not _DATA & set(PurePosixPath(f).parts):
            folders[PurePosixPath(f).parent.as_posix()] = folders.get(PurePosixPath(f).parent.as_posix(), 0) + 1
            rel = _join(path, f)
            if (ctx.repo / rel).stat().st_size > FILE_WARN and ctx.excused(_ID, rel) is None:
                lines = (ctx.repo / rel).read_bytes().count(b"\n")
                if lines > FILE_FAIL:
                    problems.append(f"{rel} is {lines} lines, over {FILE_FAIL}: split it")
                elif lines > FILE_WARN:
                    ctx.notices.append(f"{rel} is {lines} lines, over {FILE_WARN} (warns; over {FILE_FAIL} fails)")
    for folder, count in sorted(folders.items()):
        rel = _join(path, folder) if folder != "." else path
        if count > FOLDER_FILES and ctx.excused(_ID, rel) is None:
            problems.append(f"{rel}/ holds {count} files, over {FOLDER_FILES}: group them into folders")
    return problems


def scan(ctx: Context) -> tuple[list[str], list[tuple[str, str]]]:
    """`(problem lines, stray node files as (service, repo path))` of every service: what the row names, and the part a move fixes."""
    files = [p.relative_to(ctx.repo).as_posix() for p in walk(ctx.repo, "*", None, ctx.profile.ignore)]
    found = services(ctx)
    problems: list[str] = []
    strays: list[tuple[str, str]] = []
    for path, kind in found.items():
        others = [p for p in found if p != path and (path == "." or p.startswith(f"{path}/"))]
        inside = [
            r
            for f in files
            if (r := _relative_to_service(f, path)) is not None and not any(_relative_to_service(f, o) is not None for o in others)
        ]
        problems += (_python_layout if kind == "python" else _node_layout)(path, inside) + _caps(ctx, path, inside)
        if kind != "python":
            strays += [(path, _join(path, f)) for f in _node_strays(inside)]
    return problems, strays


def judge(ctx: Context) -> Finding:
    """Pass when every service has its stack's layout and stays under the caps; else name each offender."""
    found = services(ctx)
    for folder in sorted({f for s, f in ctx.profile.stack_folders if s == "node-tooling"} - {p for p, k in found.items() if k == "node"}):
        where = "the repo root" if folder == "." else f"{folder}/"
        ctx.notices.append(
            f"package.json at {where} is tooling (no runtime dependencies, no framework, no dev or start script): not a service. "
            "Declare it a [[module]] to count it as one"
        )
    if not found:
        return not_applicable("no service to judge")
    problems, _ = scan(ctx)
    if not problems:
        return passing("; ".join(f"{p if p != '.' else 'repo root'} ({k})" for p, k in found.items()) + " each have their stack's layout")
    return failing(
        "; ".join(problems),
        "python: `src/<pkg>/` with `tests/` beside `src/`; node: source under `src/`; split a folder past 25 files into feature folders "
        "and a file past 800 lines along its seams",
        FixedBy.OWNER,
    )


check(_ID, _STATEMENT, layer="stack")(judge)
