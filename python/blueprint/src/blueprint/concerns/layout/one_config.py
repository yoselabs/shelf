from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import sample_data
from blueprint.model import Context, Finding, FixedBy, check, failing, passing, toml_table, walk
from blueprint.projects import fixture_roots
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.stacks.node.tools import typescript as typescript_tool
from blueprint.tools import eslint as eslint_tool
from blueprint.tools import gitleaks as gitleaks_tool
from blueprint.tools import ruff as ruff_tool
from blueprint.tools import typos as typos_tool
from blueprint.tools.ruff import CONFIG_FILES as RUFF_CONFIG_FILES

if TYPE_CHECKING:
    from collections.abc import Callable

_ID = "layout.one-config-per-tool"
_STATEMENT = (
    "a tool's config is defined once per repo: a project that differs extends the shared base and carries only the delta (ADR 0035)"
)
_MIN_ITEMS = 3
_SAME = 0.7
_DEPTH = 4
_NOT_OURS = frozenset({"examples", "testdata", "vendor", "third_party", "site-packages"})


@dataclass(frozen=True)
class Tool:
    name: str
    files: tuple[str, ...]
    base: str
    extend: Callable[[str], str] | None
    keys: tuple[str, ...] = ("extend", "extends")


TOOLS = (
    Tool("ruff", RUFF_CONFIG_FILES, ruff_tool.PLAIN, lambda rel: f'extend = "{rel}" in its ruff.toml (or `[tool.ruff] extend`)'),
    Tool("tsconfig", (typescript_tool.TSCONFIG,), typescript_tool.BASE, lambda rel: f'"extends": "{rel}" in its tsconfig.json'),
    Tool("biome", (biome_tool.JSON, biome_tool.JSONC), biome_tool.JSON, lambda rel: f'"extends": ["{rel}"] in its biome.json'),
    Tool("eslint", (eslint_tool.RC_JSON,), ".eslintrc.base.json", lambda rel: f'"extends": "{rel}" in its .eslintrc.json'),
    Tool(
        "gitleaks",
        (gitleaks_tool.DOT, gitleaks_tool.PLAIN),
        ".config/gitleaks.toml",
        lambda rel: f'`[extend] path = "{rel}"` in its gitleaks.toml',
        ("extend",),
    ),
    Tool("hadolint", (".hadolint.yaml", "hadolint.yaml"), ".config/hadolint.yaml", None),
    Tool("yamlfmt", (".yamlfmt.yaml", ".yamlfmt"), ".config/yamlfmt.yaml", None),
    Tool("dclint", (".dclintrc", ".dclintrc.json", "dclintrc.json"), ".config/dclintrc.json", None),
    Tool("typos", (typos_tool.PLAIN, typos_tool.UNDERSCORE, ".typos.toml"), ".config/typos.toml", None),
    Tool("prettier", (".prettierrc", ".prettierrc.json", "prettier.config.json"), ".prettierrc", None),
)

_COMMENT = re.compile(r"^\s*(//|#)")


def _flatten(value: object, prefix: str = "") -> set[str]:
    if isinstance(value, dict):
        out: set[str] = set()
        for key, child in value.items():
            out |= _flatten(child, f"{prefix}{key}.")
        return out
    if isinstance(value, list):
        return {f"{prefix}[]={item!r}" for item in value} or {f"{prefix}[]"}
    return {f"{prefix}={value!r}"}


def _config_lines(text: str) -> set[str]:
    return {line.strip() for line in text.splitlines() if line.strip() and not _COMMENT.match(line)}


def _read_config(ctx: Context, rel: str, text: str) -> dict[str, object] | set[str]:
    if rel.endswith(".toml"):
        return ctx.toml(rel) or _config_lines(text)
    if rel.endswith((".json", ".jsonc", "rc")):
        body = "\n".join(line for line in text.splitlines() if not _COMMENT.match(line))
        try:
            data = json.loads(body)
        except json.JSONDecodeError as error:
            ctx.notices.append(f"{rel}: cannot parse config as JSON; comparing config as text: {error}")
            return _config_lines(text)
        if isinstance(data, dict):
            return data
        ctx.notices.append(f"{rel}: JSON config is not an object; comparing config as text")
        return _config_lines(text)
    return _config_lines(text)


def _extends(data: object, tool: Tool) -> bool:
    if not isinstance(data, dict):
        return False
    if tool.name == "gitleaks":
        ext = data.get("extend")
        return isinstance(ext, dict) and "path" in ext
    return any(k in data for k in tool.keys)


def _definitions(ctx: Context, tool: Tool) -> list[tuple[str, set[str]]]:
    found: list[tuple[str, set[str]]] = []
    roots = fixture_roots(ctx.repo)
    for name in tool.files:
        for path in walk(ctx.repo, name, _DEPTH):
            rel = path.relative_to(ctx.repo).as_posix()
            if _NOT_OURS & set(Path(rel).parts) or sample_data.position(rel, roots) is not None or "/tests/" in f"/{rel}":
                continue
            text = ctx.read(rel) or ""
            data = _read_config(ctx, rel, text)
            if _extends(data, tool):
                continue
            items = _flatten(data) if isinstance(data, dict) else data
            found.append((rel, items))
    if tool.name == "ruff":
        for path in walk(ctx.repo, "pyproject.toml", _DEPTH):
            rel = path.relative_to(ctx.repo).as_posix()
            if _NOT_OURS & set(Path(rel).parts) or sample_data.position(rel, roots) is not None or "/tests/" in f"/{rel}":
                continue
            table = toml_table(ctx.toml(rel), "tool", "ruff")
            if table and "extend" not in table:
                found.append((rel, _flatten(table)))
    return [(rel, items) for rel, items in found if len(items) >= _MIN_ITEMS]


def _same(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def _up(rel: str) -> str:
    return "../" * len(Path(rel).parent.parts)


def judge(ctx: Context) -> Finding:
    evidence: list[str] = []
    remedies: list[str] = []
    for tool in TOOLS:
        defs = _definitions(ctx, tool)
        for i, (first, a) in enumerate(defs):
            for second, b in defs[i + 1 :]:
                share = _same(a, b)
                if share < _SAME:
                    continue
                evidence.append(f"{tool.name}: {first} and {second} ({round(share * 100)}% the same settings)")
                if tool.extend is None:
                    remedies.append(f"{tool.name} cannot extend: waive with a reason, or keep one file at {tool.base} and pass it by flag")
                else:
                    base = f"{_up(second)}{tool.base}"
                    remedies.append(
                        f"{tool.name}: move the shared settings to {tool.base}, then {tool.extend(base)} carrying only the delta"
                    )
    if evidence:
        return failing("; ".join(evidence), "; ".join(dict.fromkeys(remedies)), FixedBy.OWNER)
    return passing("each tool's config is defined once, or extends a shared base")


check(_ID, _STATEMENT, layer="stack")(judge)
