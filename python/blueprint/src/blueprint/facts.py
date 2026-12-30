from __future__ import annotations

import json
import re
import tomllib
from dataclasses import asdict
from fnmatch import fnmatch
from typing import TYPE_CHECKING

from blueprint.console_scripts import console_scripts
from blueprint.fact_types import Evidence, Fact, Judgement
from blueprint.model_walk import as_list, toml_table, walk
from blueprint.names import canonical_name
from blueprint.sops_files import RULES_FILE, sops_files
from blueprint.stack_manifests import COMPOSE_FILES

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.model_types import Context, Profile

KINDS = ("library", "application", "infrastructure")
SURFACES = ("http-server", "mcp-server", "cli", "web-ui", "desktop-app", "game")
TRAITS = ("deployed", "ships-image", "holds-secrets", "stores-data", "llm-backed", "scheduled-jobs")
CLAIMS = (*KINDS, *SURFACES, *TRAITS)

DECIDERS = ("detected", "agent", "owner")
ACCEPTED, REJECTED, AWAITING = "accepted", "rejected", "awaiting judgement"


def _file(where: str) -> str:
    head, sep, tail = where.rpartition(":")
    return head if sep and tail.isdigit() else where


def judgement_problem(kind: str, claim: str, reason: str, where: str, by: str) -> tuple[Judgement | None, str | None]:
    if claim not in CLAIMS:
        lists = f"kinds {', '.join(KINDS)}; surfaces {', '.join(SURFACES)}; traits {', '.join(TRAITS)}"
        return None, f"profile.{kind} claim {claim!r} is not on the closed lists: {lists}"
    what = f"profile.{kind} {claim!r}"
    if not reason.strip():
        return None, f"{what} has no reason"
    if by not in DECIDERS:
        return None, f"{what}: decided_by {by!r} is not one of {', '.join(DECIDERS)}"
    if kind == "rejected" and not where.strip():
        return None, f"{what} needs where: the evidence it rejects (path:line)"
    return Judgement(claim, by, reason, where.strip()), None


def status(claim: str, where: str, *, evidence: bool, classified: tuple[Judgement, ...], rejected: tuple[Judgement, ...]) -> str:
    if any(j.claim == claim for j in classified):
        return ACCEPTED
    if evidence and any(j.claim == claim and _file(j.where) == _file(where) for j in rejected):
        return REJECTED
    return AWAITING


_DEPENDENCY_EVIDENCE = (
    ("mcp-server", ("mcp", "fastmcp", "fastmcp-slim")),
    ("http-server", ("fastapi", "starlette", "uvicorn", "aiohttp", "flask")),
    ("stores-data", ("sqlite*", "duckdb*", "aiosqlite", "sqlalchemy", "sqlmodel", "apsw")),
    ("llm-backed", ("anthropic", "openai", "any-llm")),
)
_NODE_DEPENDENCY_EVIDENCE = (
    ("mcp-server", ("@modelcontextprotocol/sdk", "fastmcp")),
    ("http-server", ("express", "fastify", "koa", "hono", "@nestjs/core")),
    (
        "stores-data",
        ("better-sqlite3", "sqlite3", "pg", "mysql2", "mongodb", "mongoose", "ioredis", "@prisma/client", "drizzle-orm", "duckdb"),
    ),
    ("llm-backed", ("@anthropic-ai/sdk", "openai", "ai", "@ai-sdk/*", "langchain", "@langchain/*")),
)


def _where(rel: str, line: int) -> str:
    return f"{rel}:{line}"


def is_deployed(profile: Profile) -> bool:
    return "deployed" in profile.traits


def package_json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as error:
        message = f"{path}: invalid JSON: {error}"
        raise ValueError(message) from error
    if not isinstance(data, dict):
        message = f"{path}: expected a JSON object"
        raise TypeError(message)
    return data


def _package_runtime_dependencies(data: dict[str, object]) -> set[str]:
    groups = (data.get("dependencies"), data.get("optionalDependencies"))
    return {name for group in groups if isinstance(group, dict) for name in group}


def _first_line(lines: list[str], needle: str) -> int:
    return next((i for i, ln in enumerate(lines, 1) if needle in ln), 0)


def _node_cli(ctx: Context) -> list[Fact]:
    found = []
    for path in walk(ctx.repo, "package.json", 4):
        if package_json(path).get("bin"):
            rel = path.relative_to(ctx.repo).as_posix()
            n = _first_line(path.read_text(encoding="utf-8", errors="replace").splitlines(), '"bin"')  # lossy-ok: parse
            found.append(Fact("cli", _where(rel, n) if n else rel))
    return found[:1]


def _node_dependencies(ctx: Context) -> list[Evidence]:
    found: list[Evidence] = []
    for path in walk(ctx.repo, "package.json", 4):
        have = _package_runtime_dependencies(package_json(path))
        rel = path.relative_to(ctx.repo).as_posix()
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()  # lossy-ok: parse
        for claim, names in _NODE_DEPENDENCY_EVIDENCE:
            if hit := sorted(h for h in have if any(fnmatch(h, n) for n in names)):
                n = _first_line(lines, f'"{hit[0]}"')
                found.append(Evidence(claim, _where(rel, n) if n else rel, "low"))
    return found


def _console_scripts(ctx: Context) -> list[Fact]:
    if not console_scripts(ctx):
        return []
    for p in ["pyproject.toml", *(q.relative_to(ctx.repo).as_posix() for q in walk(ctx.repo, "pyproject.toml", 4))]:
        for n, ln in enumerate((ctx.read(p) or "").splitlines(), 1):
            if ln.strip() == "[project.scripts]":
                return [Fact("cli", _where(p, n))]
    return [Fact("cli", "pyproject.toml")]


def _sops(ctx: Context) -> list[Fact]:
    found = [RULES_FILE] if ctx.read(RULES_FILE) is not None else (sops_files(ctx) or [])[:1]
    return [Fact("holds-secrets", found[0])] if found else []


def runtime_dependencies(pyproject: Path) -> set[str]:
    try:
        project = toml_table(tomllib.loads(pyproject.read_text(encoding="utf-8")), "project")
    except FileNotFoundError:
        return set()
    except tomllib.TOMLDecodeError as error:
        message = f"{pyproject}: invalid TOML: {error}"
        raise ValueError(message) from error
    specs = list(as_list(project.get("dependencies")))
    for extra in toml_table(project, "optional-dependencies").values():
        specs += as_list(extra)
    names = (re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", str(spec).strip()) for spec in specs)
    return {canonical_name(m.group()) for m in names if m}


def _dependencies(ctx: Context) -> list[Evidence]:
    found: list[Evidence] = []
    for path in walk(ctx.repo, "pyproject.toml", 4):
        rel = path.relative_to(ctx.repo).as_posix()
        have = runtime_dependencies(path)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()  # lossy-ok: parse
        for claim, names in _DEPENDENCY_EVIDENCE:
            if hit := sorted(h for h in have if any(fnmatch(h, n) for n in names)):
                pattern = re.compile(rf"[\"']{re.escape(hit[0])}[\w\[\]<>=!~. ,;-]*[\"']", re.IGNORECASE)
                n = next((i for i, ln in enumerate(lines, 1) if pattern.search(ln)), 0)
                found.append(Evidence(claim, _where(rel, n) if n else rel, "low"))
    return found


def _named_volumes(ctx: Context) -> list[Evidence]:
    for pattern in COMPOSE_FILES:
        for path in walk(ctx.repo, pattern, 3):
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()  # lossy-ok: parse
            for n, ln in enumerate(lines, 1):
                if ln.rstrip() == "volumes:" and n < len(lines) and lines[n].startswith((" ", "\t")) and lines[n].strip():
                    return [Evidence("stores-data", _where(path.relative_to(ctx.repo).as_posix(), n), "low")]
    return []


def detect_facts(ctx: Context) -> tuple[tuple[Fact, ...], tuple[Evidence, ...]]:
    facts = [*_console_scripts(ctx), *_node_cli(ctx), *_sops(ctx)]
    evidence = [*_dependencies(ctx), *_node_dependencies(ctx), *_named_volumes(ctx)]
    return tuple(dict.fromkeys(facts)), tuple(dict.fromkeys(evidence))


def as_dict(
    facts: tuple[Fact, ...],
    evidence: tuple[Evidence, ...],
    classified: tuple[Judgement, ...] = (),
    rejected: tuple[Judgement, ...] = (),
) -> dict[str, list[dict[str, str]]]:
    return {
        "facts": [
            {**asdict(f), "status": status(f.claim, f.where, evidence=False, classified=classified, rejected=rejected)} for f in facts
        ],
        "evidence": [
            {**asdict(e), "status": status(e.claim, e.where, evidence=True, classified=classified, rejected=rejected)} for e in evidence
        ],
    }


def to_classify(
    facts: tuple[Fact, ...], evidence: tuple[Evidence, ...], classified: tuple[Judgement, ...], rejected: tuple[Judgement, ...]
) -> list[str]:
    items = [(f.claim, f.where, False) for f in facts] + [(e.claim, e.where, True) for e in evidence]
    return [f"{c} (`{w}`)" for c, w, ev in items if status(c, w, evidence=ev, classified=classified, rejected=rejected) == AWAITING]


def lines(
    facts: tuple[Fact, ...],
    evidence: tuple[Evidence, ...],
    classified: tuple[Judgement, ...] = (),
    rejected: tuple[Judgement, ...] = (),
) -> list[str]:
    out: list[str] = []
    for f in facts:
        st = status(f.claim, f.where, evidence=False, classified=classified, rejected=rejected)
        out.append(f"- fact, {st}: {f.claim} (`{f.where}`)")
    for e in evidence:
        st = status(e.claim, e.where, evidence=True, classified=classified, rejected=rejected)
        if st != REJECTED:
            out.append(f"- evidence, {e.confidence} confidence, {st}: {e.claim} (`{e.where}`)")
    out += [f"- rejected: {j.claim} (`{j.where}`), by {j.decided_by}: {j.reason.strip()}" for j in rejected if _rejects(j, evidence)]
    out += [f"- accepted: {j.claim}, by {j.decided_by}: {j.reason.strip()}" for j in classified]
    pending = to_classify(facts, evidence, classified, rejected)
    if pending:
        out += ["", f"To classify ({len(pending)}), write each as `[[profile.classified]]` or `[[profile.rejected]]` in the state file:"]
        out += [f"- {p}" for p in pending]
    return out if facts or evidence or classified else ["- none detected"]


def _rejects(j: Judgement, evidence: tuple[Evidence, ...]) -> bool:
    return any(e.claim == j.claim and _file(e.where) == _file(j.where) for e in evidence)
