"""The python stack's gate steps as engine commands, so a repo's justfile defines none of them: `lint`, `format`, `spell`.

What a repo may differ in is data, never a replacement recipe (ADR 0033): `[gate]` in `.config/blueprint.toml`, or in `pyproject.toml`:

    [tool.blueprint.gate]
    lint-paths = ["packages", "tests", "tools", "conftest.py"]   # what ruff reads; default: the repo root
    spell-paths = ["packages", "docs", "README.md"]               # what codespell reads; default: its own default
    steps = ["arch", "tag-check"]                                  # more steps after the rendered ones (recipes the repo defines)

`--changed` (the per-commit gate) lints only the files changed against the base through `gate_runner changed`: a changed config file, or no
base, selects everything. `test-all` is `blueprint gate test` over every suite (`gate_test`): one runner, one queue for the test slot.
"""

from __future__ import annotations

import posixpath
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from blueprint import config, toolchain
from blueprint.gate_step import Limits, Step
from blueprint.model import toml_table
from blueprint.tools import codespell as codespell_tool
from blueprint.tools.ruff import FILES as RUFF_FILES

LINT_CONFIGS = RUFF_FILES
SPELL_CONFIGS = ("pyproject.toml", codespell_tool.RC)
ENGINE = "uv run python -I -m"  # how a rendered recipe starts one of the engine's own modules
CAPPER = "uv run python -m gate_runner capped"  # and the wrapper that caps a step's process tree (`Limits.max_rss_mb`)
DECLARED = "step-"  # a declared step's recipe name: `[[tool.blueprint.gate.step]] name = "x"` is `step-x`
_STEP_NAME = re.compile(r"[a-z][a-z0-9-]*")
_TIMEOUT = 3600.0  # seconds one tool may take
# ruff 0.17 also formats the Python fenced in Markdown; no interpreter loads a document, so no step judges one.
_NO_DOCUMENTS = ("--extend-exclude", "*.md")


def manifest(repo: Path) -> Path:
    """The Python stack's `pyproject.toml`: the repo's own at the root, else the one in the folder below it (ADR 0034)."""
    return config.manifest(repo)


def coverage_fail_under(repo: Path) -> float | None:
    """`[tool.coverage.report] fail_under` of the Python stack: coverage's own key, so not blueprint's config."""
    try:
        data = tomllib.loads(manifest(repo).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    raw = toml_table(data, "tool", "coverage", "report").get("fail_under")
    return float(raw) if isinstance(raw, int | float) and not isinstance(raw, bool) else None


def gate(repo: Path) -> config.GateConfig:
    """The gate settings of `repo` (`blueprint.config.tool`): the state file's `[gate]` and the manifest's `[tool.blueprint.gate]`."""
    return config.tool(repo)[0].gate


def spell_paths(repo: Path) -> list[str]:
    """The `spell-paths` of the Python stack in `repo` (relative to its folder, where the recipe runs codespell)."""
    return list(gate(repo).spell_paths)


def lint_paths(repo: Path) -> list[str]:
    """The `lint-paths` of the Python stack in `repo` (relative to its folder, where the recipe runs ruff)."""
    return list(gate(repo).lint_paths)


def extra_steps(repo: Path) -> tuple[str, ...]:
    """The steps `[tool.blueprint.gate] steps` adds to `check`, in order."""
    return gate(repo).steps


def generated(repo: Path, *, settings: config.GateConfig | None = None) -> tuple[config.Generated, ...]:
    """The `[[tool.blueprint.gate.generated]]` entries that name a generator, a command with `{out}` and outputs."""
    return tuple(g for g in (settings or gate(repo)).generated if g.name and "{out}" in g.command and g.outputs)


def _inputs(reads: tuple[str, ...]) -> tuple[str, ...]:
    """The globs that start a declared step: what it reads and its project's declaration, or everything when it declares no reads."""
    return (*reads, "*pyproject.toml") if reads else ("*",)


def generated_steps(entries: tuple[config.Generated, ...]) -> tuple[Step, ...]:
    """The `generated-<name>` step of each entry: the engine compares what its command writes with the committed outputs."""
    return tuple(
        Step(
            f"generated-{g.name}",
            (f"{ENGINE} blueprint.generated {g.name}",),
            (f"# {g.name}: what `{g.command}` writes into a temp folder equals the committed {', '.join(g.outputs)}.",),
            reads=_inputs((*(o if Path(o).suffix else f"{o}/*" for o in g.outputs), *g.reads) if g.reads else ()),
            needs=g.needs,
        )
        for g in entries
    )


def declared(repo: Path, *, settings: config.GateConfig | None = None) -> tuple[Step, ...]:
    """The `[[tool.blueprint.gate.step]]` entries with a lowercase-hyphen name and a one-line command, as `step-<name>` steps."""
    out = []
    for d in (settings or gate(repo)).declared:
        command = d.run[0].strip() if d.run else ""
        if not (_STEP_NAME.fullmatch(d.name) and command and "\n" not in command):
            continue
        cap = d.limits.max_rss_mb
        doc = f"# {d.name}: the declared command" + (f", its tree capped at {cap} MB resident" if cap else "") + "."
        run = (command.replace("{{", '{{ "{{" }}'),)
        out.append(Step(f"{DECLARED}{d.name}", run, (doc,), reads=_inputs(d.reads or ()), needs=d.needs, limits=Limits(cap), env=d.env))
    return tuple(out)


def release_gate(repo: Path) -> bool:
    """Only an explicit boolean opts a repo into rendering the release gate."""
    return gate(repo).release_gate


def adr_index(repo: Path) -> bool:
    """Only an explicit boolean opts a repo into the generated `docs/adr/INDEX.md` (`blueprint.adr_index`)."""
    return gate(repo).adr_index


def norm(path: str) -> str:
    """A `lint-paths` entry as a repo-relative POSIX path: `./src`, `src/` and `src//` are `src`; the root (`.`, `./`, empty) is `""`."""
    clean = posixpath.normpath(path.strip() or ".")
    return "" if clean == "." else clean.removeprefix("./")


def under(path: str, roots: list[str]) -> bool:
    """Whether `path` is inside a `lint-paths` entry (a folder holds what is below it, a file is itself); no entries means the whole repo.

    The one reading shared by `lint-changed`'s globs, the commit hook and the `gate.lint-paths-cover-python` row.
    """
    if not roots:
        return True
    return any(not r or path == r or path.startswith(f"{r}/") for r in map(norm, roots))


def _globs(repo: Path, paths: list[str], suffix: str) -> list[str]:
    """`gate_runner changed` patterns for `paths`: a folder is everything below it (with `suffix`), a file is itself."""
    if not paths:
        return [f"*{suffix}"]
    globs = []
    for raw in paths:
        p = norm(raw)
        globs.append(f"{p}/*{suffix}" if p and (repo / p).is_dir() else p or f"*{suffix}")
    return globs


def lint_globs(repo: Path) -> list[str]:
    """`gate_runner changed` patterns for the Python files under the declared `lint-paths`."""
    return _globs(repo, lint_paths(repo), ".py")


def _anchor(repo: Path) -> tuple[Path, str]:
    """The git top level `repo` sits in, and `repo`'s folder below it as a prefix (`backend/`; empty at the top).

    `gate_runner changed` reports git-root paths for tracked changes and folder-relative ones for untracked files, so a folder below the
    top is asked through the top, never through itself: asked from `backend/` it would find nothing and report "no file changed".
    """
    if (repo / ".git").exists():
        return repo, ""
    done = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=repo, capture_output=True, text=True, check=False, timeout=60)
    # Only git's own newline goes: a folder name may end in whitespace.
    top = Path(done.stdout.rstrip("\n")).resolve() if done.returncode == 0 and done.stdout.rstrip("\n") else repo
    here = repo.resolve()
    return (top, "") if top == here or top not in here.parents else (top, f"{here.relative_to(top).as_posix()}/")


def outside_globs(folder: Path, prefix: str) -> list[str]:
    """Repo-root globs for the `lint-paths` and `spell-paths` of the stack in `folder` (`prefix`: `backend/`) that leave it (`../tools`)."""
    if not prefix:
        return []
    declared = [paths for paths in (lint_paths(folder), spell_paths(folder)) if paths]  # none declared: the folder itself
    found = (posixpath.normpath(f"{prefix}{g}") for paths in declared for g in _globs(folder, paths, ""))
    return list(dict.fromkeys(g for g in found if not g.startswith(prefix)))


def changed(repo: Path, globs: list[str], configs: tuple[str, ...], *, scope: str) -> list[str] | None:
    """The files to check (paths relative to `repo`), or None when git or gate_runner failed (the caller then checks everything)."""
    top, prefix = _anchor(repo)
    cmd = [sys.executable, "-m", "gate_runner", "changed", "--scope", scope]
    for name in configs:
        if (repo / name).is_file():
            cmd += ["--config", f"{prefix}{name}"]
    # The state file that holds the settings is a config of the same linters; it sits at the root, not in the stack's folder.
    if configs and (source := config.engine_file(repo)) and source.is_relative_to(top.resolve()):
        cmd += ["--config", source.relative_to(top.resolve()).as_posix()]
    # Normalised on the way in and back: a configured path may leave the folder (`../tools`), and git names no path through `..`.
    done = subprocess.run(
        cmd + [posixpath.normpath(f"{prefix}{g}") for g in globs], cwd=top, capture_output=True, check=False, timeout=_TIMEOUT
    )
    if done.returncode != 0:
        return None
    return [posixpath.relpath(f, prefix or ".") for f in done.stdout.decode().split("\0") if f]


def _call(cmd: list[str], repo: Path) -> int:
    return subprocess.run(cmd, cwd=repo, check=False, timeout=_TIMEOUT).returncode


def lint(repo: Path) -> int:
    """Every declared path: ruff, then codespell (one gate step for the per-file linters)."""
    linted, spelled = _run_lint(repo, only_changed=False), _run_spell(repo, only_changed=False)
    return linted or spelled


def lint_changed(repo: Path) -> int:
    """Only the files changed against the base, by ruff and by codespell; everything when none can be told."""
    linted, spelled = _run_lint(repo, only_changed=True), _run_spell(repo, only_changed=True)
    return linted or spelled


def _run_lint(repo: Path, *, only_changed: bool) -> int:
    paths = lint_paths(repo) or ["."]
    targets = paths
    if only_changed:
        files = changed(repo, _globs(repo, lint_paths(repo), ".py"), LINT_CONFIGS, scope="changed")
        if files is not None:
            if not files:
                sys.stdout.write("skipped lint: no Python file changed\n")
                return 0
            targets = files
    sys.stdout.write(
        f"gate-note: {len(targets)} {'files' if only_changed else 'paths'}\n"
    )  # the gate's step line shows it (gate_runner.note)
    ruff = toolchain.for_stack("python").argv("ruff", repo)
    check = [*ruff, "check", *(["--force-exclude"] if only_changed else []), *targets]
    form = [*ruff, "format", "--check", *_NO_DOCUMENTS, *(["--force-exclude"] if only_changed else []), *targets]
    checked, formatted = _call(check, repo), _call(form, repo)
    return checked or formatted


def format_(repo: Path) -> int:
    return _call([*toolchain.for_stack("python").argv("ruff", repo), "format", *_NO_DOCUMENTS, *(lint_paths(repo) or ["."])], repo)


def spell(repo: Path) -> int:
    """Every declared path."""
    return _run_spell(repo, only_changed=False)


def spell_changed(repo: Path) -> int:
    """Only the files changed against the base; everything when none can be told."""
    return _run_spell(repo, only_changed=True)


def _run_spell(repo: Path, *, only_changed: bool) -> int:
    paths = spell_paths(repo)
    targets = paths
    if only_changed:
        files = changed(repo, _globs(repo, paths, ""), SPELL_CONFIGS, scope="changed")
        if files is not None:
            if not files:
                sys.stdout.write("skipped spell: no file changed\n")
                return 0
            targets = files
    return _call([*toolchain.for_stack("python").argv("codespell", repo), *targets], repo)
