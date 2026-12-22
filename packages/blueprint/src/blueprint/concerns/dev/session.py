"""`dev.session-declared`: a repo with a Python module and a Vite module declares one dev session for them.

`.config/dev.toml` holds one `[[service]]` per module, and the Python module has `any-dev` in its `dev` dependency group, sourced from the
shelf git tag like every shelf dependency (`stack.shelf-sources` judges the spelling). Without it each developer starts the two servers by
hand on numbers of their own, and every worktree collides with every other. The remediation is the file drafted from the detected
modules: the Vite command is proposed, the backend's entry command is the owner's to write.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import dev_session, shelf_sources
from blueprint.concerns.dev.verdict import STATUS
from blueprint.concerns.stacks.stack import PROVISIONAL_NOTE, provisional_finding
from blueprint.fix import Fix
from blueprint.model import Finding, check, failing, not_applicable, passing, toml_table

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.model import Context

ID = "dev.session-declared"
PACKAGE = "any-dev"
_PYTHON_STACKS = frozenset({"python-uv", "python"})
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_DRAFT = """write {spec} with one service per module (the backend's entry command is yours to fill in):
[[service]]
name = "api"
cwd = "{python}"
command = ["<the server command>", "--fd", "{{fd}}"]
ready = "/healthz"

[[service]]
name = "web"
cwd = "{node}"
command = ["pnpm", "exec", "vite", "--host", "127.0.0.1", "--port", "{{port}}", "--strictPort"]
needs = ["api"]
primary = true"""
_DEPENDENCY = (
    f"add `{PACKAGE}` to the `dev` dependency group of {{pyproject}} and a `[tool.uv.sources]` git entry for it at the shelf snapshot tag "
    "(`uv run blueprint apply` runs `uv add`), then `uv lock`"
)


def _in_module_folder(cwd: str, folder: str) -> bool:
    """Whether a service started in `cwd` runs in `folder` (a module folder, or `.` for the repo root)."""
    here = PurePosixPath(cwd or ".").as_posix().removeprefix("./")
    return here == folder or (folder == "." and here == ".") or (folder != "." and here.startswith(f"{folder}/"))


def _services(ctx: Context) -> list[dict[str, object]]:
    raw = ctx.toml(dev_session.SPEC).get("service", [])
    return [s for s in raw if isinstance(s, dict)] if isinstance(raw, list) else []


def has_dependency(ctx: Context, pyproject: str) -> bool:
    data = ctx.toml(pyproject)
    group = toml_table(data, "dependency-groups").get("dev")
    specs = [g for g in group if isinstance(g, str)] if isinstance(group, list) else []
    names = [m.group(0).lower().replace("_", "-").replace(".", "-") for g in specs if (m := _NAME.match(g))]
    source = toml_table(data, "tool", "uv", "sources").get(PACKAGE)
    return PACKAGE in names and isinstance(source, dict) and "git" in source


def _pin_as_tag(name: str, tag: str) -> Callable[[str], str]:
    """`uv add name @ git+url@tag` records the tag as `rev`; the shelf spelling is `tag` (a no-op when the entry is not there yet)."""
    line = re.compile(rf'^({re.escape(name)} = \{{.*?)\brev = "{re.escape(tag)}"', re.MULTILINE)
    return lambda text: line.sub(rf'\1tag = "{tag}"', text)


def _add_any_dev(ctx: Context) -> Fix | None:
    """The `any-dev` dev dependency from the shelf snapshot tag, as a PEP 508 direct reference (every uv takes it, `--git` is newer).

    `uv add` writes `rev = "<tag>"`, so the entry is rewritten to the shelf's `tag =` spelling and the lock refreshed after it.
    """
    pyproject, folder = ctx.py("pyproject.toml"), ctx.py_folder()
    if not (ctx.repo / pyproject).is_file() or has_dependency(ctx, pyproject):
        return None
    tag = shelf_sources.snapshot_tag()
    where = [] if folder == "." else ["--directory", folder]
    reference = f"{PACKAGE} @ git+{shelf_sources.canonical_url()}@{tag}#subdirectory=packages/{PACKAGE}"
    return Fix(
        commands=[["uv", "add", *where, "--group", "dev", reference]],
        edits={pyproject: _pin_as_tag(PACKAGE, tag)},
        after=[["uv", "lock", *where]],
    )


@check(
    ID,
    "a repo with a Python module and a Vite module declares `.config/dev.toml`, one service each, and `any-dev` in the Python dev group",
    layer="stack",
    fix=_add_any_dev,
)
def judge(ctx: Context) -> Finding:
    """Judge the spec against the modules the profile detected; a repo without both modules is not concerned."""
    vite = sorted({root for name, root in ctx.profile.frameworks if name == "vite"})
    if not vite or not _PYTHON_STACKS & set(ctx.profile.stacks):
        return not_applicable("no Python module together with a Vite module")
    python, pyproject = ctx.py_folder(), ctx.py("pyproject.toml")
    problems: list[str] = []
    fixes: list[str] = []
    if not dev_session.declared(ctx.repo):
        problems.append(f"no {dev_session.SPEC} for the Python module {python} and the Vite module {', '.join(vite)}")
        fixes.append(_DRAFT.format(spec=dev_session.SPEC, python=python, node=vite[0]))
    else:
        cwds = [str(s.get("cwd", ".")) for s in _services(ctx)]
        missing = [folder for folder in (python, *vite) if not any(_in_module_folder(c, folder) for c in cwds)]
        problems += [f"{dev_session.SPEC} has no service in {folder}" for folder in missing]
        if problems:
            fixes.append(f"add a `[[service]]` with `cwd` in each module named, to {dev_session.SPEC}")
    if not has_dependency(ctx, pyproject):
        problems.append(f"`{PACKAGE}` is not in the dev dependency group of {pyproject} with a git source")
        fixes.append(_DEPENDENCY.format(pyproject=pyproject))
    if not problems:
        where = ", ".join((python, *vite))
        return passing(f"{dev_session.SPEC} has a service in {where}; {PACKAGE} is a dev dependency{PROVISIONAL_NOTE}")
    return provisional_finding(STATUS, failing("; ".join(problems), "\n".join(fixes)))
