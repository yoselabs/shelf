from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import gate_py, generated, stack_descriptions
from blueprint.concerns.stacks.profile_data import load_profiles
from blueprint.model import SKIP_DIRS, Finding, FixedBy, check, failing, is_skipped, not_applicable, passing
from blueprint.profile import load_state
from blueprint.projects import roots
from blueprint.stacks.node import node_gate
from blueprint.tools import languages

if TYPE_CHECKING:
    from blueprint.model import Context, Profile

_STATEMENT = "every code file belongs to a manifest root; workspace members are listed and every root is covered by the gate (ADR 0034)"
_SUPPORT = frozenset(
    {"scripts", "tools", "tests", "test", "examples", "example", "docs", "deploy", "generated", "vendor", "third_party", "testdata"}
)
_LANGUAGES = {**languages.ENDINGS, ".rs": "rust", ".go": "go"}


def _nested(folder: str) -> bool:
    parts = Path(folder).parts if folder != "." else ()
    return len(parts) > 1 or any(p.startswith(".") for p in parts)


def code_bases(profile: Profile) -> list[tuple[str, str]]:
    profiles = load_profiles()
    folders = [(s, f) for s, f in profile.stack_folders if s in profile.stacks]
    folders += [(s, ".") for s in profile.stacks if s not in {stack for stack, _ in folders}]
    return [
        (s, f)
        for s, f in folders
        if s != "node-tooling"
        and not _nested(f)
        and (s not in profiles or profiles[s].family == "language")
        and s not in {"nix", "shell", "compose", "dockerfile"}
    ]


def _unowned(ctx: Context, owners: tuple[tuple[str, str], ...]) -> list[str]:
    listing = ctx.listing()
    if listing is None:
        return []
    state = load_state(ctx.repo)
    outputs = tuple(output for entry in generated.entries(ctx.repo).values() for output in entry.outputs)
    ignored = (*state.skip, *state.shared, *outputs, *(m.build for m in state.modules if m.build))
    return [
        file
        for file in listing.visible
        if _LANGUAGES.get(Path(file).suffix) not in {None, languages.SHELL, languages.UNKNOWN}
        and (ctx.repo / file).is_file()
        and not any(p.startswith(".") or p in _SUPPORT | SKIP_DIRS for p in Path(file).parts)
        and not is_skipped(file, ignored)
        and not any((folder == "." or file.startswith(f"{folder}/")) for folder, _ in owners)
    ]


def judge(ctx: Context) -> Finding:
    state = load_state(ctx.repo)
    found = roots(ctx.repo, state.skip)
    if unlisted := [root for root in found if root.unlisted_in]:
        return failing(
            "; ".join(f"{r.language} package {r.folder}/ is unlisted in workspace {r.unlisted_in}/" for r in unlisted),
            "list each package in its language workspace's members (uv/Cargo) or packages/workspaces (pnpm/npm), removing conflicting "
            "exclusions; or move it outside that workspace; then render the gate",
            FixedBy.OWNER,
        )
    if unsupported := [r for r in found if r.language not in {languages.PYTHON, languages.NODE}]:
        return failing(
            "; ".join(f"{r.language} root {r.folder}/ has no rendered gate" for r in unsupported),
            "add gate support for each root's language before accepting this layout",
            FixedBy.OWNER,
        )
    owners = tuple((root.folder, root.language) for root in found)
    owners += tuple((m.path, m.stack) for m in state.modules if m.stack != languages.NODE)
    owners += tuple((part.folder, part.language) for part in stack_descriptions.parts(ctx.repo, languages.NODE))
    if unowned := _unowned(ctx, owners):
        return failing(
            "code under no manifest root: " + ", ".join(unowned),
            "add the language's project manifest beside the code or move it into an existing root; then render the gate",
            FixedBy.OWNER,
        )
    if gap := gate_py.root_coverage(ctx.repo, ctx.profile.stacks) or node_gate.coverage(ctx.repo):
        return gap
    return (
        passing("; ".join(f"{r.language} root in {r.folder}/" for r in found))
        if found
        else not_applicable("no manifest root or application code detected")
    )


check("layout.stacks-in-own-folders", _STATEMENT, layer="stack")(judge)
