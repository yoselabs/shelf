from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import agents_block, agents_docs, template
from blueprint.fix import Fix
from blueprint.profile import STATE_FILE

if TYPE_CHECKING:
    from pathlib import Path

ID = "agents.adopt-docs"


def offered(repo: Path) -> bool:
    if not (repo / agents_block.FILE).is_file():
        return False
    text = agents_block.read_agents(repo)
    return agents_block.BEGIN not in text and agents_block.END not in text


def conflicts(repo: Path) -> list[str]:
    if not offered(repo) or not (repo / template.FOLDER).is_dir():
        return []
    return [
        f"{template.FOLDER}/{name}.md"
        for name in agents_docs.names(repo)
        if (repo / template.FOLDER / f"{name}.md").exists() or (repo / template.FOLDER / f"{name}.md").is_symlink()
    ]


def proposal(repo: Path) -> tuple[Fix | None, list[str]]:
    try:
        if not offered(repo):
            return None, []
        texts, missing = agents_docs.rendered(repo)
        block = agents_block.block(repo)
        blocked = conflicts(repo)
    except ModuleNotFoundError as exc:
        return None, [f"adopt agent docs: {exc}"]
    if agents_block.on(repo) and not blocked:
        return None, []
    notes = [
        f"adopt agent docs: set `{key}` under [agents] in {STATE_FILE}" for key in sorted({k for keys in missing.values() for k in keys})
    ]
    notes += [f"adopt agent docs: {path}: existing file, never overwritten; reconcile it before adoption" for path in blocked]
    if notes or block is None:
        return None, notes
    original = (repo / agents_block.FILE).read_bytes().decode("utf-8")
    separator = "" if original.endswith("\n\n") else "\n" if original.endswith("\n") else "\n\n"
    fix = Fix(creates={agents_block.FILE: original + separator + block + "\n", **texts})
    return fix, ["adopt agent docs (optional; approve the plan to append the managed block and create docs/agents)"]
