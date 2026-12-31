from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING, Protocol

from blueprint import gate_py
from blueprint.gate_step import RENDERED_HEADER, Part, Step
from blueprint.profile import detect_stacks

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Iterable
    from pathlib import Path

    from blueprint.config import GateConfig
    from blueprint.model import Context

STEP = "images"
_DOCKERFILES = "'*Dockerfile' '*Dockerfile.*' '*Containerfile'"
_COMPOSES = "'*compose*.yml' '*compose*.yaml'"
_BUILD_CHECK = (
    'while IFS= read -r -d "" f; do ctx=$({engine} blueprint.image_placement "$f") || {{ rc=1; continue; }}; '
    'docker build --check -f "$f" "$ctx" || rc=1; done < <({files})'
)


class ComposeRunner(Protocol):
    def __call__(self, *argv: str, timeout: float) -> subprocess.CompletedProcess[str] | None: ...


def part(repo: Path, *, settings: GateConfig | None = None) -> Part | None:
    stacks = detect_stacks(repo)
    dockerfiles, composes = "dockerfile" in stacks, "compose" in stacks
    if not (dockerfiles or composes):
        return None
    tools = [
        *(("hadolint", "dockerfmt", "docker") if dockerfiles else ()),
        *(("yamlfmt", "docker", "conftest") if composes else ()),
    ]
    lines = [
        f"for t in {' '.join(dict.fromkeys(tools))}; do",
        '    command -v "$t" >/dev/null || { echo "images: $t is not installed -- run just tools" >&2; exit 2; }',
        "done",
        "rc=0",
    ]
    if dockerfiles:
        lines += _dockerfile_lines(repo, settings or gate_py.gate(repo))
    if composes:
        lines += _compose_lines(repo, settings or gate_py.gate(repo))
    lines.append('exit "$rc"')
    kinds = " and ".join(
        kind
        for kind, present in (
            ("Dockerfiles (hadolint, dockerfmt, BuildKit's `docker build --check`)", dockerfiles),
            ("compose files (safety policy, yamlfmt, Compose's schema check)", composes),
        )
        if present
    )
    doc = (
        f"# Image files: {kinds}.",
        "# `docker build --check` parses and lints the Dockerfile with BuildKit and runs no layer; a failing RUN is the image build's.",
    )
    return Part("images.just", RENDERED_HEADER, (Step(STEP, tuple(lines), doc, attrs=("script",)),))


def _flag(repo: Path, tool: str, flag: str, rel: str) -> str:
    return f"{tool} {flag} {rel}" if (repo / rel).is_file() else tool


def format_written(ctx: Context, paths: Iterable[str], *, execute: ComposeRunner | None = None) -> str:
    files = sorted(name for name in paths if re.search(r"compose[^/]*\.ya?ml$", name) and ctx.path(name).is_file())
    if not files:
        return ""
    for name in files:
        path = ctx.path(name)
        if path.is_symlink() or not path.resolve().is_relative_to(ctx.repo.resolve()):
            return f"{name}: refusing Compose formatting through a symlink or outside the repository"
    argv = shlex.split(_flag(ctx.repo, "yamlfmt", "-conf", ".config/yamlfmt.yaml"))
    run = ctx.run_fresh if execute is None else execute
    done = run(*argv, *files, timeout=60)
    if done is None:
        return "yamlfmt could not run; install the images tools with just tools"
    return "" if done.returncode == 0 else f"yamlfmt failed: {done.stderr or done.stdout or str(done.returncode)}"


def _dockerfile_lines(repo: Path, gate: GateConfig) -> list[str]:
    files = f"git ls-files -z {_DOCKERFILES} | {{ grep -zv '\\.dockerignore$' || true; }}"
    lines = [f"{gate_py.ENGINE} blueprint.dockerfile_safety || rc=1"]
    if gate.image_pins:
        flags = "".join(f" --context {shlex.quote(c)}" for c in gate.image_pin_contexts)
        lines.append(f"{gate_py.ENGINE} blueprint.recipes.check_dockerfile_pins{flags} || rc=1")
    lines += [
        f"{files} | xargs -0 -r {_flag(repo, 'hadolint', '-c', '.config/hadolint.yaml')} || rc=1",
        f"{files} | xargs -0 -r -n1 dockerfmt --check -n || rc=1",
        _BUILD_CHECK.format(files=files, engine=gate_py.ENGINE),
    ]
    return lines


def _shell_word(word: str) -> str:
    if "$" not in word:
        return shlex.quote(word)
    escaped = re.sub(r'([\\"$`])', r"\\\1", word)
    return f'"{escaped}"'


def _compose_lines(repo: Path, gate: GateConfig) -> list[str]:
    files = f"git ls-files -z {_COMPOSES}"
    pins = []
    if gate.image_pins:
        flags = "".join(f" --exempt {_shell_word(e)}" for e in gate.image_pin_exempt)
        pins.append(f"{gate_py.ENGINE} blueprint.compose_pins{flags} || rc=1")
    return [
        *pins,
        f"{gate_py.ENGINE} blueprint.compose_safety || rc=1",
        f"{files} | xargs -0 -r {_flag(repo, 'yamlfmt', '-conf', '.config/yamlfmt.yaml')} -lint || rc=1",
        f"{gate_py.ENGINE} blueprint.compose_schema || rc=1",
    ]
