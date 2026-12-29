from __future__ import annotations

import re
import shlex
from typing import TYPE_CHECKING

from blueprint import gate_py
from blueprint.gate_step import RENDERED_HEADER, Part, Step
from blueprint.profile import detect_stacks

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.config import GateConfig

STEP = "images"
_DOCKERFILES = "'*Dockerfile' '*Dockerfile.*' '*Containerfile'"
_COMPOSES = "'*compose*.yml' '*compose*.yaml'"
_BUILD_CHECK = (
    'while IFS= read -r -d "" f; do case "$f" in deploy/*) ctx=. ;; *) ctx=$(dirname "$f") ;; esac; '
    'docker build --check -f "$f" "$ctx" || rc=1; done < <({files})'
)


def part(repo: Path, *, settings: GateConfig | None = None) -> Part | None:
    stacks = detect_stacks(repo)
    dockerfiles, composes = "dockerfile" in stacks, "compose" in stacks
    if not (dockerfiles or composes):
        return None
    tools = [*(("hadolint", "dockerfmt", "docker") if dockerfiles else ()), *(("dclint", "yamlfmt", "docker") if composes else ())]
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
            ("compose files (dclint, yamlfmt, Compose's schema check)", composes),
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


def _dockerfile_lines(repo: Path, gate: GateConfig) -> list[str]:
    files = f"git ls-files -z {_DOCKERFILES} | {{ grep -zv '\\.dockerignore$' || true; }}"
    lines = []
    if gate.image_pins:
        flags = "".join(f" --context {shlex.quote(c)}" for c in gate.image_pin_contexts)
        lines.append(f"{gate_py.ENGINE} blueprint.recipes.check_dockerfile_pins{flags} || rc=1")
    lines += [
        f"{files} | xargs -0 -r {_flag(repo, 'hadolint', '-c', '.config/hadolint.yaml')} || rc=1",
        f"{files} | xargs -0 -r -n1 dockerfmt --check -n || rc=1",
        _BUILD_CHECK.format(files=files),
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
        f"{files} | xargs -0 -r {_flag(repo, 'dclint', '-c', '.config/dclintrc.json')} --max-warnings 0 || rc=1",
        f"{files} | xargs -0 -r {_flag(repo, 'yamlfmt', '-conf', '.config/yamlfmt.yaml')} -lint || rc=1",
        'compose() { if command -v docker-compose >/dev/null; then docker-compose "$@"; else docker compose "$@"; fi; }',
        f'while IFS= read -r -d "" f; do compose -f "$f" config --no-interpolate -q || rc=1; done < <({files})',
    ]
