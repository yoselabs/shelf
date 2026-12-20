"""The dev surfaces of a repo: the places a dev server's port, host and proxy are written, read as lines with their file and line number.

A surface is the session spec's commands, a Vite config, a `dev`-named just recipe, a `dev`-named script of a package.json beside a Vite
config, and (for urls only) the frontend's own source. Product defaults elsewhere (a Python `DEFAULT_PORT`) are never read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import dev_session

if TYPE_CHECKING:
    from blueprint.model import Context

_VITE_CONFIG = re.compile(r"vite\.config\.[cm]?[jt]s")
_JUSTFILE_NAMES = frozenset({"justfile", "Justfile", ".justfile"})
_RENDERED = ".config/blueprint/"
_RECIPE = re.compile(r"^@?(dev[\w-]*)\b[^:=\n]*:(?!=)")
_DEV_SCRIPT = re.compile(r'\s*"dev[^"]*"\s*:\s*"(?P<value>(?:[^"\\]|\\.)*)"')
_COMMENT = re.compile(r"\s*(#|//|/\*|\*)")
_SOURCE_SUFFIXES = ("ts", "tsx", "js", "jsx", "mjs", "vue", "svelte")


@dataclass(frozen=True)
class Hit:
    """One line of a dev surface: the repo-relative file, its 1-based line and the text."""

    path: str
    line: int
    text: str

    def at(self) -> str:
        return f"{self.path}:{self.line}"


def vite_configs(ctx: Context) -> list[str]:
    """The tracked or untracked-not-ignored `vite.config.*` files, repo-relative."""
    listed = ctx.listing()
    return [] if listed is None else sorted(p for p in listed.visible if _VITE_CONFIG.fullmatch(PurePosixPath(p).name))


def file_lines(ctx: Context, path: str) -> list[Hit]:
    """Every non-comment line of one file of the repo."""
    return [Hit(path, number, line) for number, line in enumerate((ctx.read(path) or "").splitlines(), 1) if not _COMMENT.match(line)]


def _dev_recipe_body(path: str, text: str) -> list[Hit]:
    """The body lines of every recipe named `dev` or `dev-...` in a justfile."""
    found: list[Hit] = []
    inside = False
    for number, line in enumerate(text.splitlines(), 1):
        if line[:1] not in {" ", "\t", ""}:
            inside = bool(_RECIPE.match(line))
        elif inside and line.strip() and not _COMMENT.match(line):
            found.append(Hit(path, number, line))
    return found


def _script_hits(ctx: Context, path: str) -> list[Hit]:
    """The `dev*` entries of a package.json (its scripts), each with its line: a line of the file, not a parse of it."""
    return [
        Hit(path, number, match["value"])
        for number, line in enumerate((ctx.read(path) or "").splitlines(), 1)
        if (match := _DEV_SCRIPT.match(line))
    ]


def _dev_justfiles(ctx: Context) -> list[str]:
    listed = ctx.listing()
    paths: tuple[str, ...] = () if listed is None else listed.visible
    return sorted(p for p in paths if not p.startswith(_RENDERED) and (PurePosixPath(p).name in _JUSTFILE_NAMES or p.endswith(".just")))


def declared(ctx: Context) -> bool:
    """Whether the repo declares a dev session: `.config/dev.toml`."""
    return ctx.path(dev_session.SPEC).is_file()


def present(ctx: Context) -> bool:
    """Whether the repo has any dev surface: a session spec or a Vite config."""
    return declared(ctx) or bool(vite_configs(ctx))


def lines(ctx: Context) -> list[Hit]:
    """Every non-comment line of the dev surfaces: the spec, each Vite config, each dev recipe body, each dev script."""
    found: list[Hit] = []
    if declared(ctx):
        found += file_lines(ctx, dev_session.SPEC)
    configs = vite_configs(ctx)
    for path in configs:
        found += file_lines(ctx, path)
    for path in _dev_justfiles(ctx):
        text = ctx.read(path) or ""
        if "dev" in text:
            found += _dev_recipe_body(path, text)
    for folder in sorted({str(PurePosixPath(c).parent) for c in configs}):
        package = "package.json" if folder == "." else f"{folder}/package.json"
        found += _script_hits(ctx, package)
    return found


def source_urls(ctx: Context, pattern: str) -> list[Hit]:
    """The lines of each Vite folder's own `src/` (tests left out) that match the ERE `pattern`: one `git grep`, not one open per file."""
    found: list[Hit] = []
    for folder in sorted({str(PurePosixPath(c).parent) for c in vite_configs(ctx)}):
        src = "src" if folder == "." else f"{folder}/src"
        globs = [f"{src}/*.{suffix}" for suffix in _SOURCE_SUFFIXES]
        skip = [":(exclude)*.test.*", ":(exclude)*.spec.*", ":(exclude)*__tests__*"]
        out = ctx.git("grep", "-n", "-I", "--untracked", "-E", pattern, "--", *globs, *skip) or ""
        for entry in out.splitlines():
            path, _, rest = entry.partition(":")
            number, _, text = rest.partition(":")
            if number.isdigit():
                found.append(Hit(path, int(number), text))
    return found
