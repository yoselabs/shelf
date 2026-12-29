from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import agent_docs_manifest, dev_session, template
from blueprint.model_types import Profile
from blueprint.model_walk import walk_memo
from blueprint.profile import load_state, manifest_profile

if TYPE_CHECKING:
    from pathlib import Path

FILE = "AGENTS.md"
BEGIN, END = "<!-- blueprint:begin -->", "<!-- blueprint:end -->"
NO_TEMPLATES = "the agent-doc templates (the any-knowledge package) are not installed: `uv add --dev any-knowledge`"
NO_MARKERS = "no managed block (blueprint:begin/end markers)"
_TEMPLATE = "agents-md-block.md"
_ROW = "| [docs/agents/{n}.md](docs/agents/{n}.md) | before writing or changing {n} code |"


def on(repo: Path) -> bool:
    return BEGIN in read_agents(repo) or (repo / template.FOLDER).is_dir()


_MAX_AGENTS_BYTES = 1_048_576


def read_agents(repo: Path) -> str:
    try:
        path = repo / FILE
        if path.stat().st_size > _MAX_AGENTS_BYTES:
            message = f"cannot read AGENTS.md: larger than {_MAX_AGENTS_BYTES} bytes"
            raise ModuleNotFoundError(message, path=FILE)
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as exc:
        reason = (exc.strerror or type(exc).__name__) if isinstance(exc, OSError) else "invalid UTF-8"
        message = f"cannot read AGENTS.md: {reason}"
        raise ModuleNotFoundError(message, path=FILE) from exc


def _walk_profile(repo: Path) -> Profile:
    memo = walk_memo()
    known = None if memo is None else memo.get(("manifest-profile", repo))
    if isinstance(known, Profile):
        return known
    profile = manifest_profile(repo, load_state(repo))
    if memo is not None:
        memo["manifest-profile", repo] = profile
    return profile


def _doc_names(repo: Path, folder: Path) -> list[str]:
    profile = _walk_profile(repo)
    subjects = agent_docs_manifest.read(folder / "agent-docs.toml").required
    names: list[str] = []
    for found in (*profile.stacks, *(f for f, _ in profile.frameworks)):
        name = found.split("-")[0]
        if (folder / "agents" / f"{found}.md").is_file():
            name = found
        if name not in subjects and not (folder / "agents" / f"{name}.md").is_file():
            continue
        template.require_templates([f"agents/{name}.md"])
        if name not in names:
            names.append(name)
    return names


def read_template(folder: Path, name: str) -> str:
    try:
        return (folder / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        reason = (exc.strerror or type(exc).__name__) if isinstance(exc, OSError) else "invalid UTF-8"
        message = f"agent-doc templates unavailable: cannot read {name}: {reason}"
        raise ModuleNotFoundError(message) from exc


def block(repo: Path) -> str | None:
    folder = template.templates_dir()
    if folder is None:
        return None
    template.require_templates([_TEMPLATE])
    rows = "\n".join(_ROW.format(n=n) for n in _doc_names(repo, folder))
    text = read_template(folder, _TEMPLATE)
    line = f"{dev_session.AGENTS_LINE}\n" if dev_session.declared(repo) else ""
    return text.replace("{{dev_line}}\n", line).replace("{{stack_rows}}", rows).strip()


def region(text: str, begin: str, end: str) -> str | None:
    if begin not in text or end not in text:
        return None
    return text[text.index(begin) : text.index(end) + len(end)]


def _current(text: str) -> str | None:
    return region(text, BEGIN, END)


def drift(repo: Path) -> list[str]:
    if not on(repo):
        return []
    rendered = block(repo)
    if rendered is None:
        return [f"{FILE}: {NO_TEMPLATES}"]
    path = repo / FILE
    current = _current(read_agents(repo)) if path.is_file() else None
    if current is None:
        return [f"{FILE}: {NO_MARKERS}"]
    if current == rendered:
        return []
    return [f"{FILE}: the managed block differs from what the blueprint renders (never edit between the markers)"]


def write(repo: Path) -> list[str]:
    if not on(repo) or (rendered := block(repo)) is None:
        return []
    path = repo / FILE
    text = read_agents(repo) if path.is_file() else "# AGENTS.md\n"
    current = _current(text)
    updated = text.replace(current, rendered, 1) if current is not None else text.rstrip("\n") + "\n\n" + rendered + "\n"
    if updated == text:
        return []
    path.write_text(updated, encoding="utf-8")
    return [f"{FILE} (managed block)"]
