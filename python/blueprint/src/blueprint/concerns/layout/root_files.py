from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import hook_config, image_placement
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

_DEPLOY = ("compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml")
_DEPLOY_EDITS = (
    "then in the compose file `build.context: .` becomes `..`; build.dockerfile stays relative to that unchanged context, "
    "and every other path in it "
    "(volumes, env_file, secrets) gains `../`; recipes that run docker add `-f deploy/<file>`"
)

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
    if not isinstance(value, str):
        return False
    text = value.replace("\\", "/")
    return text.removeprefix("./").startswith(".cache/") or text.startswith("../.cache/")


def _cache_fixes(ctx: Context) -> list[tuple[str, str]]:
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
    if sum(1 for p in discover(ctx.repo, ctx.profile.ignore) if not p.workspace) < 2:
        return []
    return [(name, f"deploy/{name}") for name in _DEPLOY if (ctx.repo / name).is_file()]


def _move(ctx: Context, name: str, target: str) -> str:
    if name == ".dclintrc" and (text := (ctx.read(name) or "").strip()) and not text.startswith(("{", "[")):
        return (
            f"convert .dclintrc (YAML) to JSON, dropping its comments (JSON has none), save it as {target} and `git rm .dclintrc` "
            f"(a plain rename leaves YAML in a .json file and dclint fails with `Unexpected token`)"
        )
    return f"git mv {name} {target}"


def judge(ctx: Context) -> Finding:
    at_root = [(name, target) for name, target in MOVABLE.items() if (ctx.repo / name).is_file()]
    spanning = _spanning_root_images(ctx)
    at_root += spanning
    images = image_placement.findings(ctx.repo)
    caches = _cache_fixes(ctx)
    if not at_root and not caches and not images:
        return passing("tool config is in .config/ and caches are in .cache/ (nothing at the root could move)")
    evidence = [f"{name} at the root" for name, _ in at_root] + [e for e, _ in (*caches, *images)]
    remedy = "; ".join(_move(ctx, name, target) for name, target in at_root)
    remedy = "; ".join(part for part in (remedy, *(r for _, r in images)) if part)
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
        remedy += f"; for {names}: {_DEPLOY_EDITS} (ADR 0035: shared deployment topology belongs in deploy/)"
    if caches:
        remedy += (
            ("; " if remedy else "")
            + "set in the Python manifest: "
            + "; ".join(r for _, r in caches)
            + " (and ignore `.cache/` in .gitignore)"
        )
    return failing(", ".join(evidence), remedy, FixedBy.OWNER)


check(_ID, _STATEMENT, layer="stack")(judge)
