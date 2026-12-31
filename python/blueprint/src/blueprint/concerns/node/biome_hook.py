from __future__ import annotations

import re
import shlex
import sys
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import hook_config
from blueprint.receipt import content_digest
from blueprint.stack_manifests import python_stack_folder

if TYPE_CHECKING:
    from pathlib import Path

WARNING = (
    "Repointing no longer judges build outputs; sample folders (tests/fixtures and evals/**/fixtures "
    "under configured fixture roots); formatting and import order under testdata and __snapshots__. "
    "Lint findings are judged against frozen counts."
)
_HOOK = re.compile(r"^(?P<indent> +)- id: (?P<id>[\w-]+)[ \t]*$", re.MULTILINE)
_ENTRY = re.compile(r"^(?P<indent> +)entry: (?P<command>[^\n]+)$", re.MULTILINE)
_RAW = re.compile(
    r"(?:^|[;&|]\s*|\b-c\s+['\"])(?:env\s+)?(?:\w+=\S+\s+)*"
    r"(?:pnpm\s+.*?\bexec\s+|npx\s+)?(?:[\w./-]+/)?biome\b"
)
_SIMPLE = re.compile(r"(?:pnpm exec |npx )?biome check \.\Z")


@dataclass(frozen=True)
class Proposal:
    digest: str = ""
    warning: str = ""
    after: bytes = b""
    raw: bool = False


def _invocation(repo: Path) -> str | None:
    folder = python_stack_folder(repo)
    manifest = repo / folder / "pyproject.toml"
    if not manifest.is_file():
        return None
    data = tomllib.loads(manifest.read_text())
    project = data.get("project", {})
    requirements = [*project.get("dependencies", []), *(dep for deps in data.get("dependency-groups", {}).values() for dep in deps)]
    if not any(isinstance(dep, str) and re.match(r"blueprint(?:\b|\[)", dep) for dep in requirements):
        return None
    option = f" --project {shlex.quote(folder)}" if folder != "." else ""
    return f"uv run{option} python -I -m blueprint gate folder-lint --repo ."


def _edits(text: str, invocation: str | None) -> tuple[list[tuple[int, int, str]], list[str]]:
    edits: list[tuple[int, int, str]] = []
    notes: list[str] = []
    for hook in _HOOK.finditer(text):
        boundary = re.search(rf"^(?! *#| *$) {{0,{len(hook['indent'])}}}\S", text[hook.end() :], re.MULTILINE)
        end = hook.end() + boundary.start() if boundary else len(text)
        block = text[hook.end() : end]
        entry = _ENTRY.search(block)
        if entry is None or not any(_RAW.search(ln.strip().strip("'\"")) for ln in [entry["command"], *block.splitlines()]):
            continue
        fields = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        allowed = all(re.fullmatch(r"(?:name: [\w .-]+|entry: .+|language: system|pass_filenames: false)", ln) for ln in fields)
        local = list(re.finditer(r"^ *- repo: (.+)$", text[: hook.start()], re.MULTILINE))
        safe = (
            allowed
            and all(ln.startswith(hook["indent"] + "  ") for ln in block.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))
            and len(fields) == len({ln.split(":", 1)[0] for ln in fields})
            and "language: system" in fields
            and "pass_filenames: false" in fields
            and local
            and local[-1][1] == "local"
            and not re.search(r"^(?:exclude|files|default_stages):|^[^#\n]*[&*]|<<:", text, re.MULTILINE)
            and _SIMPLE.fullmatch(entry["command"])
        )
        if not safe or invocation is None:
            reason = "no working Blueprint invocation" if invocation is None else "cannot prove it merely runs Biome"
            notes.append(f"{hook['id']}: raw Biome hook left unchanged: {reason}")
            continue
        start = hook.end() + entry.start("command")
        edits.append((start, hook.end() + entry.end("command"), invocation))
    return edits, notes


def inspect(repo: Path) -> Proposal:
    relative = hook_config.locate(repo)
    path = repo / relative
    if any(p.is_symlink() for p in (path, path.parent)):
        return Proposal(warning=f"{relative}: hook config left unchanged: symlink")
    if not path.is_file():
        return Proposal()
    before = path.read_bytes()
    text = before.decode("utf-8")
    edits, notes = _edits(text, _invocation(repo))
    if not edits:
        return Proposal(warning="; ".join(notes), raw=bool(notes))
    for start, end, replacement in reversed(edits):
        text = text[:start] + replacement + text[end:]
    after = text.encode("utf-8")
    warning = "; ".join([WARNING, *notes])
    digest = content_digest(relative.encode() + b"\0" + before + b"\0" + warning.encode() + b"\0" + after)
    return Proposal(digest, warning, after, raw=True)


def plan(repo: Path) -> tuple[str, ...]:
    proposal = inspect(repo)
    if not proposal.warning:
        return ()
    if not proposal.digest:
        return (proposal.warning,)
    return (
        (
            f"Biome hook proposal (separate approval only): {proposal.warning} "
            f"Approve: blueprint apply --repo {shlex.quote(str(repo))} --approve-biome-hook {proposal.digest}"
        ),
    )


def pending(repo: Path) -> str:
    return "apply: the unchanged Biome hook can fail on findings blueprint has frozen\n" if inspect(repo).raw else ""


def approve(repo: Path, digest: str) -> int:
    proposal = inspect(repo)
    if not proposal.digest or digest != proposal.digest:
        sys.stderr.write("apply: stale or unavailable Biome hook proposal; regenerate the plan; nothing written\n")
        return 2
    (repo / hook_config.locate(repo)).write_bytes(proposal.after)
    sys.stdout.write("apply: approved Biome hook proposal applied\n")
    return 0
