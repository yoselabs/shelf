"""`layout.root-files-in-config`: tool config files live in `.config/` and caches in `.cache/`, not at the repo root (ADR 0035).

Only what the tool reads from another place when told to is judged (the measurements are in the ADR), and only what the engine reads in the
new place too: a file the repo cannot move never fails the row. The justfile, `.config/blueprint/`
(row `layout.blueprint-parts-in-config`) and package.json are not listed here. A root Dockerfile or compose file fails only in a repo of
two or more projects (it spans them):
the move is to `deploy/`; a Dockerfile in a project folder, or in a one-project repo, never fails.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import hook_config
from blueprint.model import Context, Finding, FixedBy, check, failing, passing
from blueprint.projects import discover
from blueprint.tools import coverage as coverage_tool
from blueprint.tools import gitleaks as gitleaks_tool
from blueprint.tools import mise as mise_tool
from blueprint.tools import typos as typos_tool
from blueprint.tools.ruff import CONFIG_FILES as RUFF_CONFIG_FILES

if TYPE_CHECKING:
    from collections.abc import Sequence

_ID = "layout.root-files-in-config"
_STATEMENT = "tool config files sit in .config/ and caches in .cache/, not at the repo root (ADR 0035)"

# root name -> where it goes; the rendered recipes pass the flag (hadolint -c, yamlfmt -conf, dclint -c, gitleaks --config).
MOVABLE: dict[str, str] = {
    gitleaks_tool.DOT: ".config/gitleaks.toml",
    ".hadolint.yaml": ".config/hadolint.yaml",
    ".hadolint.yml": ".config/hadolint.yaml",
    ".yamlfmt.yaml": ".config/yamlfmt.yaml",
    ".yamlfmt": ".config/yamlfmt.yaml",
    ".dclintrc": ".config/dclintrc.json",
    ".dclintrc.json": ".config/dclintrc.json",
    typos_tool.PLAIN: ".config/typos.toml",
    typos_tool.UNDERSCORE: ".config/typos.toml",
    ".typos.toml": ".config/typos.toml",
    ".pre-commit-config.yaml": ".config/pre-commit-config.yaml",
    mise_tool.CONFIG: ".config/mise.toml",
    mise_tool.LOCK: ".config/mise.lock",
    "gate-inputs.toml": ".config/gate-inputs.toml",
}

# Root image files that span projects (ADR 0035): the Dockerfile and compose names `deploy/` takes.
_DEPLOY = ("Dockerfile", "Containerfile", "compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml")
_DEPLOY_EDITS = (
    "then in the compose file `build.context: .` becomes `..` and `build.dockerfile: Dockerfile` becomes `deploy/Dockerfile` "
    "(the context stays the repo root, so the Dockerfile's COPY paths do not change), and every other path in it "
    "(volumes, env_file, secrets) gains `../`; recipes that run docker add `-f deploy/<file>`"
)

# (table path in pyproject.toml, key, value, config files that mean the tool is configured somewhere else)
_CACHES: tuple[tuple[tuple[str, ...], str, str, tuple[str, ...]], ...] = (
    (("tool", "ruff"), "cache-dir", ".cache/ruff", RUFF_CONFIG_FILES),
    (("tool", "coverage", "run"), "data_file", ".cache/coverage", (coverage_tool.RC,)),
)


def _table(data: dict[str, object], path: Sequence[str]) -> dict[str, object] | None:
    node: object = data
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node if isinstance(node, dict) else None


def _in_cache(value: object) -> bool:
    """Whether a cache path points into `.cache/` (from the Python folder, `../.cache/` reaches the repo's)."""
    if not isinstance(value, str):
        return False
    text = value.replace("\\", "/")
    return text.removeprefix("./").startswith(".cache/") or text.startswith("../.cache/")


def _cache_fixes(ctx: Context) -> list[tuple[str, str]]:
    """`(evidence, remedy)` per cache setting a used tool still leaves at the tool default; empty without a Python manifest."""
    data = ctx.toml(ctx.py("pyproject.toml"))
    up = "" if ctx.py_folder() == "." else "../"
    found = []
    for path, key, value, others in _CACHES:
        table = _table(data, path)
        if table is None or any((ctx.repo / ctx.py(name)).is_file() for name in others) or _in_cache(table.get(key)):
            continue
        dotted = ".".join(path)
        found.append((f"{dotted} {key} is not under .cache/", f'[{dotted}] {key} = "{up}{value}"'))
    return found


def _spanning_root_images(ctx: Context) -> list[tuple[str, str]]:
    """Root Dockerfile and compose files of a repo with two or more projects (workspace members are one with their root)."""
    if sum(1 for p in discover(ctx.repo, ctx.profile.ignore) if not p.workspace) < 2:
        return []
    return [(name, f"deploy/{name}") for name in _DEPLOY if (ctx.repo / name).is_file()]


def _move(ctx: Context, name: str, target: str) -> str:
    """The move for one file. A `.dclintrc` that is YAML must not be renamed to `.json`: the rendered recipe reads that name as JSON."""
    if name == ".dclintrc" and (text := (ctx.read(name) or "").strip()) and not text.startswith(("{", "[")):
        return (
            f"convert .dclintrc (YAML) to JSON, dropping its comments (JSON has none), save it as {target} and `git rm .dclintrc` "
            f"(a plain rename leaves YAML in a .json file and dclint fails with `Unexpected token`)"
        )
    return f"git mv {name} {target}"


def judge(ctx: Context) -> Finding:
    """Pass when no movable file is at the root and every used tool keeps its cache under `.cache/`."""
    at_root = [(name, target) for name, target in MOVABLE.items() if (ctx.repo / name).is_file()]
    spanning = _spanning_root_images(ctx)
    at_root += spanning
    caches = _cache_fixes(ctx)
    if not at_root and not caches:
        return passing("tool config is in .config/ and caches are in .cache/ (nothing at the root could move)")
    evidence = [f"{name} at the root" for name, _ in at_root] + [e for e, _ in caches]
    remedy = "; ".join(_move(ctx, name, target) for name, target in at_root)
    if any(name == ".pre-commit-config.yaml" for name, _ in at_root):
        remedy += (
            f". The hooks must be installed with the config's path: run `{hook_config.MOVED_INSTALL}` in every existing clone and worktree "
            "after the move (a shim installed before it still looks for the root file, and every commit then fails)"
        )
    if at_root:
        remedy += (
            ". Then `uv run blueprint gate render`: the rendered recipes pass the new path to each tool; "
            "a flag is needed in every recipe or hook that runs the tool, so a hand-written one must add it"
        )
    if spanning:
        names = ", ".join(n for n, _ in spanning)
        remedy += f"; for {names}: {_DEPLOY_EDITS} (ADR 0035: it spans projects; one project's own Dockerfile stays in its folder)"
    if caches:
        remedy += (
            ("; " if remedy else "")
            + "set in the Python manifest: "
            + "; ".join(r for _, r in caches)
            + " (and ignore `.cache/` in .gitignore)"
        )
    return failing(", ".join(evidence), remedy, FixedBy.OWNER)


check(_ID, _STATEMENT, layer="stack")(judge)
