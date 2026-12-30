from __future__ import annotations

import json
import re
import tomllib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_PNPM_IMAGE_FIRST_MAJOR = 11
_COREPACK_LAST_NODE_MAJOR = 24

IGNORE = """.git
**/.git
**/.env
**/.env.*
**/.ssh
**/*.key
**/*.pem
**/.venv
**/__pycache__
**/node_modules
**/.cache
"""


def read_pin_table(path: Path) -> dict[str, object]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def repository_toolpin_image(project: Path, repo: Path, name: str) -> str:
    for folder in dict.fromkeys((project, *project.parents)):
        if not folder.is_relative_to(repo):
            break
        for rel in (".config/mise.toml", "mise.toml"):
            path = folder / rel
            if path.is_file():
                raw = read_pin_table(path).get("tools")
                tools: dict[str, object] = raw if isinstance(raw, dict) else {}
                if name in tools:
                    value = tools[name]
                    if isinstance(value, dict):
                        spec: dict[str, object] = value
                        return str(spec.get("version", ""))
                    return str(value)
    return ""


def numeric_runtimepin_image(value: str, name: str) -> str:
    if not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", value):
        message = f"{name} needs a numeric version pin in the repository"
        raise ValueError(message)
    return value


def runtimepin_image(project: Path, repo: Path, name: str) -> str:
    names = (".python-version",) if name == "python" else (".node-version", ".nvmrc")
    for folder in (project, *project.parents):
        if not folder.is_relative_to(repo):
            break
        for rel in names:
            path = folder / rel
            if path.is_file():
                return numeric_runtimepin_image(path.read_text(encoding="utf-8").strip().removeprefix("v"), name)
    return numeric_runtimepin_image(repository_toolpin_image(project, repo, name), name)


def pin_image(image: str, resolver: Callable[[str], str]) -> str:
    digest = resolver(image)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        message = f"registry returned an invalid digest for {image}"
        raise ValueError(message)
    return f"{image}@{digest}"


def python_stages(project: Path, repo: Path, prefix: str, workdir: str, resolver: Callable[[str], str]) -> tuple[str, str]:
    runtime = runtimepin_image(project, repo, "python")
    uv = numeric_runtimepin_image(repository_toolpin_image(project, repo, "uv"), "uv")
    if not (project / "uv.lock").is_file():
        message = f"{project}/uv.lock is required"
        raise ValueError(message)
    base, tool = pin_image(f"python:{runtime}-slim-bookworm", resolver), pin_image(f"ghcr.io/astral-sh/uv:{uv}", resolver)
    text = f"""FROM {base} AS build
COPY --from={tool} /uv /uvx /bin/
WORKDIR {workdir}
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY {prefix}pyproject.toml {prefix}uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \\
    uv sync --frozen --no-dev --no-editable --no-install-local
COPY . /app/
RUN --mount=type=cache,target=/root/.cache/uv \\
    uv sync --frozen --no-dev --no-editable

FROM {base} AS runtime
ENV PATH="{workdir}/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
"""
    return text, "python"


def node_stages(project: Path, repo: Path, prefix: str, workdir: str, resolver: Callable[[str], str]) -> tuple[str, str]:
    runtime = runtimepin_image(project, repo, "node")
    manifest: object = json.loads((project / "package.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        message = "package.json must contain an object"
        raise TypeError(message)
    package: dict[str, object] = manifest
    manager = str(package.get("packageManager", ""))
    pnpm = numeric_runtimepin_image(manager.removeprefix("pnpm@").split("+", 1)[0] if manager.startswith("pnpm@") else "", "pnpm")
    if not (project / "pnpm-lock.yaml").is_file():
        message = f"{project}/pnpm-lock.yaml is required"
        raise ValueError(message)
    if int(pnpm.split(".")[0]) >= _PNPM_IMAGE_FIRST_MAJOR:
        install = f'COPY --from={pin_image(f"ghcr.io/pnpm/pnpm:{pnpm}", resolver)} /opt/pnpm /opt/pnpm\nENV PATH="/opt/pnpm:$PATH"\n'
    else:
        if int(runtime.split(".")[0]) > _COREPACK_LAST_NODE_MAJOR:
            message = "pnpm 10 requires a Node pin with bundled Corepack (Node 24 or earlier)"
            raise ValueError(message)
        install = f"RUN corepack enable && corepack prepare pnpm@{pnpm} --activate\n"
    base = pin_image(f"node:{runtime}-bookworm-slim", resolver)
    text = f"""FROM {base} AS base
{install}
FROM base AS build
WORKDIR {workdir}
ENV CI=true
COPY {prefix}package.json {prefix}pnpm-lock.yaml ./
RUN --mount=type=cache,target=/pnpm/store \\
    pnpm install --frozen-lockfile --store-dir=/pnpm/store --config.enable-global-virtual-store=false
COPY . /app/
RUN pnpm run --if-present build
RUN --mount=type=cache,target=/pnpm/store \\
    pnpm prune --prod --store-dir=/pnpm/store --config.enable-global-virtual-store=false

FROM base AS runtime
ENV NODE_ENV=production
"""
    return text, "node"
