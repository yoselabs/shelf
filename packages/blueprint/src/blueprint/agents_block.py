"""The AGENTS.md managed block: rendered by `blueprint gate render` between its markers, compared by `render --check` (shelf-m9xf.1).

On when AGENTS.md has the markers or the repo has docs/agents/. The text is the any-knowledge template `agents-md-block.md`, found
through `template.templates_dir` (no import, ADR 0017), with one row per stack or framework doc the templates have. Outside the
markers AGENTS.md is the repo's own and never touched.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import agent_docs_manifest, dev_session, template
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
    """Whether the repo carries the block: AGENTS.md has the markers, or the repo has docs/agents/."""
    return BEGIN in read_agents(repo) or (repo / template.FOLDER).is_dir()


_MAX_AGENTS_BYTES = 1_048_576


def read_agents(repo: Path) -> str:
    """Read AGENTS.md, with missing content empty and unreadable or over-1-MiB content a typed refusal."""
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


def _doc_names(repo: Path, folder: Path) -> list[str]:
    """The stack and framework docs this repo needs: a detected one whose name, or name before `-` (python-uv), has a template."""
    profile = manifest_profile(repo, load_state(repo))  # stacks and frameworks only: no fact scan per call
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
    """Read a template or raise a named unavailable-template failure."""
    try:
        return (folder / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        reason = (exc.strerror or type(exc).__name__) if isinstance(exc, OSError) else "invalid UTF-8"
        message = f"agent-doc templates unavailable: cannot read {name}: {reason}"
        raise ModuleNotFoundError(message) from exc


def block(repo: Path) -> str | None:
    """The block as the templates render it for this repo, markers included; None when the templates are not installed."""
    folder = template.templates_dir()
    if folder is None:
        return None
    template.require_templates([_TEMPLATE])
    rows = "\n".join(_ROW.format(n=n) for n in _doc_names(repo, folder))
    text = read_template(folder, _TEMPLATE)
    line = f"{dev_session.AGENTS_LINE}\n" if dev_session.declared(repo) else ""
    return text.replace("{{dev_line}}\n", line).replace("{{stack_rows}}", rows).strip()


def region(text: str, begin: str, end: str) -> str | None:
    """The region of `text` from `begin` to `end`, markers included, or None without both markers."""
    if begin not in text or end not in text:
        return None
    return text[text.index(begin) : text.index(end) + len(end)]


def _current(text: str) -> str | None:
    """The block in `text`, markers included, or None without both markers."""
    return region(text, BEGIN, END)


def drift(repo: Path) -> list[str]:
    """One line per difference between AGENTS.md and the rendered block; nothing when the repo does not carry it."""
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
    """Write the block between the markers, or append it; return what changed."""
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
