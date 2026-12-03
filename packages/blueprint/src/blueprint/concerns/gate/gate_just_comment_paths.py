r"""Gate just-comment-paths: a backticked path in a justfile comment exists, or the comment has drifted (shelf-zc4m.10).

Design (strict first, widen only after the shelf and a fixture show no false finding):
- Where: every comment line (`#`, not a `#!` shebang, indented or not) of the justfile, of each file it imports, of each `mod`
  module's file (`<folder>/mod.just`, `<folder>.just`, `<folder>/justfile`) and of what those import. just resolves an import from
  the importing file's folder, so `../.config/x.just` in `ui/mod.just` is read.
- What is a path: a token between single backticks, one word of `[\w.@/-]` with a `/` in it, that ends in a known file extension or in `/`.
  A bare `queue.py` is an example name, not a reference (the shelf's own python.just comment, 2026-12-03): never judged.
  Never: a glob, a URL, a flag, a placeholder (`<x>`, `$X`, `{{ }}`), a command (it has spaces), an absolute or `~` path, a bare
  word such as `pass/fail` (no extension, no trailing slash).
- Where it resolves: from the repo root, then from the folder of the module the comment sits in (a module's recipes run there), then
  from the `[working-directory('x')]` of the recipe the comment sits above or inside (a2kay: `evals/` above a backend recipe
  is `backend/evals/`).
- Generated paths: a path git ignores (`coverage.xml`, `dist/`) is a build output a clean clone lacks, so it is skipped.
- Not done yet: checking that a word after the path is inside the file.
"""

from __future__ import annotations

import posixpath
import re

from blueprint import gate_graph
from blueprint.model import Context, Finding, FixedBy, failing, not_applicable, passing

EXTENSIONS = frozenset(
    [
        "py",
        "toml",
        "json",
        "yaml",
        "yml",
        "md",
        "ts",
        "tsx",
        "js",
        "jsx",
        "mjs",
        "cjs",
        "just",
        "sh",
        "lock",
        "cfg",
        "ini",
        "txt",
        "css",
        "html",
        "feature",
        "xml",
        "csv",
    ]
)
_SPAN = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
_WORD = re.compile(r"^[\w.@-]+(?:/[\w.@-]+)*/?$")
_IMPORT = re.compile(r"^import\??\s+['\"]([^'\"]+)['\"]", re.MULTILINE)
_MOD = re.compile(r"^mod\??\s+([A-Za-z_][\w-]*)(?:\s+['\"]([^'\"]+)['\"])?", re.MULTILINE)


def path_token(span: str) -> str | None:
    """The span when it is a path this row judges (see the module note), else None."""
    if "/" not in span or not _WORD.match(span) or span.startswith(("-", "/")):
        return None
    if span.endswith("/"):
        return span
    stem, _, extension = posixpath.basename(span).rpartition(".")
    return span if stem and extension in EXTENSIONS else None


def _sources(ctx: Context, name: str, folder: str, seen: set[str]) -> list[tuple[str, str, str]]:
    """(file, its text, its module folder) for `name` and what it imports and mounts, recursively."""
    if name in seen or (text := ctx.read(name)) is None:
        return []
    seen.add(name)
    here = posixpath.dirname(name)
    found = [(name, text, folder)]
    for rel in _IMPORT.findall(text):
        found += _sources(ctx, posixpath.normpath(posixpath.join(here, rel)), folder, seen)
    for module, given in _MOD.findall(text):
        base = posixpath.join(here, module)
        for candidate in [given] if given else [f"{base}/mod.just", f"{base}.just", f"{base}/justfile"]:
            path = posixpath.normpath(posixpath.join(here, candidate)) if given else candidate
            if ctx.read(path) is not None:
                found += _sources(ctx, path, posixpath.normpath(posixpath.join(here, module)), seen)
                break
    return found


_WORKING_DIRECTORY = re.compile(r"working-directory\(\s*['\"]([^'\"]+)['\"]")


def _wds(attribute_line: str) -> list[str]:
    return _WORKING_DIRECTORY.findall(attribute_line)


def _comments(text: str) -> list[tuple[int, str, list[str]]]:
    """(line number, comment, folders the recipe it belongs to runs in): a comment above `[working-directory('backend')]` or inside
    that recipe's body names paths relative to `backend` (a2kay's justfile, 2026-12-04: `evals/` means `backend/evals/`)."""
    lines = text.splitlines()
    found: list[tuple[int, str, list[str]]] = []
    pending: list[str] = []  # working directories of the attribute lines just read, for the recipe header that follows
    body: list[str] = []  # working directories of the recipe whose body is being read
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        indented = line[:1] in {" ", "\t"}
        if stripped.startswith("#") and not stripped.startswith("#!"):
            folders = body
            if not indented:
                j = i + 1
                while j < len(lines) and (not lines[j].strip() or lines[j].lstrip().startswith("#")):
                    j += 1
                folders: list[str] = []
                while j < len(lines) and lines[j].startswith("["):
                    folders += _wds(lines[j])
                    j += 1
            found.append((i + 1, stripped, folders))
        elif not stripped or indented:
            continue
        elif stripped.startswith("["):
            pending += _wds(stripped)
        else:
            body = pending
            pending = list[str]()
    return found


def _ignored(ctx: Context, rel: str) -> bool:
    done = ctx.run("git", "check-ignore", "-q", rel)
    return done is not None and done.returncode == 0


def _exists(ctx: Context, token: str, folder: str, working: list[str]) -> bool:
    roots = ["", *(r for r in [folder, *working] if r != ".")]
    return any(ctx.path(posixpath.join(root, token)).exists() or _ignored(ctx, posixpath.join(root, token)) for root in roots)


def comment_paths(ctx: Context) -> Finding:
    """Every backticked path in a justfile comment exists from the repo root or from the comment's module folder."""
    gate = gate_graph.load(ctx)
    if gate is None:
        return not_applicable("no gate: gate.one-command reports the missing one")
    start = next(name for name in gate_graph.JUSTFILES if ctx.read(name) is not None)
    missing: list[str] = []
    checked = 0
    for file, text, folder in _sources(ctx, start, ".", set()):
        for number, comment, working in _comments(text):
            for span in _SPAN.findall(comment):
                if (token := path_token(span)) is None:
                    continue
                checked += 1
                if not _exists(ctx, token, folder, working):
                    missing.append(f"{file}:{number} `{token}`")
    if missing:
        return failing(
            f"a comment names a path that does not exist, so it has drifted from the code: {'; '.join(missing)}",
            "correct the path in the comment (or delete the comment), or write it without backticks if it is not a path",
            FixedBy.AGENT,
        )
    return passing(f"every path named in a justfile comment exists ({checked} checked)")
