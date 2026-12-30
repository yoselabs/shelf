from __future__ import annotations

import json
import re
import shlex
import sys
import tomllib
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from blueprint import image_registry
from blueprint.config_at import as_table

if TYPE_CHECKING:
    import argparse
    from pathlib import Path

_PNPM_IMAGE_FIRST_MAJOR = 11
_COREPACK_LAST_NODE_MAJOR = 24

_IGNORE = """.git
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
_SMOKE = """#!/bin/sh
set -eu
if [ "$#" -eq 1 ] && [ "$1" = --help ]; then
    echo 'Usage: deploy/smoke.sh <image-ref>'
    exit 0
fi
if [ "$#" -ne 1 ] || [ -z "$1" ] || [ "${1#-}" != "$1" ]; then
    echo 'Usage: deploy/smoke.sh <image-ref>' >&2
    exit 2
fi
container=$(docker run --detach --pull=never "$1")
trap 'docker rm --force "$container" >/dev/null' EXIT
trap 'exit 1' HUP INT TERM
attempt=0
while [ "$attempt" -lt 60 ]; do
    state=$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}' "$container")
    case "$state" in
        'running healthy') exit 0 ;;
        'running starting') ;;
        *) docker logs "$container"; echo "smoke: $state" >&2; exit 1 ;;
    esac
    attempt=$((attempt + 1))
    sleep 1
done
docker logs "$container"
echo 'smoke: healthcheck did not pass within 60 seconds' >&2
exit 1
"""


def _toml(path: Path) -> dict[str, object]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _tool(project: Path, repo: Path, name: str) -> str:
    for folder in dict.fromkeys((project, *project.parents)):
        if not folder.is_relative_to(repo):
            break
        for rel in (".config/mise.toml", "mise.toml"):
            path = folder / rel
            if path.is_file():
                tools = as_table(_toml(path).get("tools"))
                if name in tools:
                    value = tools[name]
                    return str(as_table(value).get("version", "")) if isinstance(value, dict) else str(value)
    return ""


def _version(value: str, name: str) -> str:
    if not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", value):
        message = f"{name} needs a numeric version pin in the repository"
        raise ValueError(message)
    return value


def _runtime(project: Path, repo: Path, name: str) -> str:
    names = (".python-version",) if name == "python" else (".node-version", ".nvmrc")
    for folder in (project, *project.parents):
        if not folder.is_relative_to(repo):
            break
        for rel in names:
            path = folder / rel
            if path.is_file():
                return _version(path.read_text(encoding="utf-8").strip().removeprefix("v"), name)
    return _version(_tool(project, repo, name), name)


def _pin(image: str) -> str:
    digest = image_registry.resolve(image)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        message = f"registry returned an invalid digest for {image}"
        raise ValueError(message)
    return f"{image}@{digest}"


def _python(project: Path, repo: Path, prefix: str, workdir: str) -> tuple[str, str]:
    runtime = _runtime(project, repo, "python")
    uv = _version(_tool(project, repo, "uv"), "uv")
    if not (project / "uv.lock").is_file():
        message = f"{project}/uv.lock is required"
        raise ValueError(message)
    base, tool = _pin(f"python:{runtime}-slim-bookworm"), _pin(f"ghcr.io/astral-sh/uv:{uv}")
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


def _node(project: Path, repo: Path, prefix: str, workdir: str) -> tuple[str, str]:
    runtime = _runtime(project, repo, "node")
    manifest: object = json.loads((project / "package.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        message = "package.json must contain an object"
        raise TypeError(message)
    manager = str(as_table(manifest).get("packageManager", ""))
    pnpm = _version(manager.removeprefix("pnpm@").split("+", 1)[0] if manager.startswith("pnpm@") else "", "pnpm")
    if not (project / "pnpm-lock.yaml").is_file():
        message = f"{project}/pnpm-lock.yaml is required"
        raise ValueError(message)
    if int(pnpm.split(".")[0]) >= _PNPM_IMAGE_FIRST_MAJOR:
        install = f'COPY --from={_pin(f"ghcr.io/pnpm/pnpm:{pnpm}")} /opt/pnpm /opt/pnpm\nENV PATH="/opt/pnpm:$PATH"\n'
    else:
        if int(runtime.split(".")[0]) > _COREPACK_LAST_NODE_MAJOR:
            message = "pnpm 10 requires a Node pin with bundled Corepack (Node 24 or earlier)"
            raise ValueError(message)
        install = f"RUN corepack enable && corepack prepare pnpm@{pnpm} --activate\n"
    base = _pin(f"node:{runtime}-bookworm-slim")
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


def _dockerfile(repo: Path, project: Path, context: Path, command: str, health_url: str) -> str:
    argv = shlex.split(command)
    if not argv:
        message = "--command must name the service's executable"
        raise ValueError(message)
    url = urlsplit(health_url)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
        message = "--health-url must be an HTTP(S) URL without credentials"
        raise ValueError(message)
    rel = project.relative_to(context).as_posix()
    prefix = "" if rel == "." else rel + "/"
    workdir = "/app" if rel == "." else "/app/" + rel
    if not re.fullmatch(r"[a-zA-Z0-9_./-]+", workdir):
        message = "project paths must contain only letters, numbers, underscores, dots, slashes and hyphens"
        raise ValueError(message)
    if (project / "pyproject.toml").is_file():
        text, executable = _python(project, repo, prefix, workdir)
        probe = f"import urllib.request; urllib.request.urlopen({health_url!r}, timeout=3).close()"
    elif (project / "package.json").is_file():
        text, executable = _node(project, repo, prefix, workdir)
        probe = (
            f"fetch({json.dumps(health_url)}, {{signal: AbortSignal.timeout(3000)}})"
            ".then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"
        )
    else:
        message = f"{project} needs a Python (uv) or Node (pnpm) service manifest"
        raise ValueError(message)
    check = [executable, "-c" if executable == "python" else "-e", probe]
    return f"""# syntax={_pin("docker/dockerfile:1")}

{text}WORKDIR {workdir}
COPY --from=build --chown=10001:10001 /app /app
USER 10001:10001
HEALTHCHECK --interval=2s --timeout=5s --start-period=5s --retries=10 CMD {json.dumps(check)}
CMD {json.dumps(argv)}
"""


def write(repo: Path, project: Path, context: Path, command: str, health_url: str) -> list[Path]:
    if not project.is_relative_to(repo) or not context.is_relative_to(repo) or not project.is_relative_to(context):
        message = "project and context must be inside the repository; context must contain the project"
        raise ValueError(message)
    if context not in {project, repo}:
        message = "a spanning build uses the repository root as --context"
        raise ValueError(message)
    folder = project if context == project else repo / "deploy"
    dockerfile = folder / "Dockerfile"
    ignore = folder / "Dockerfile.dockerignore"
    smoke = repo / "deploy/smoke.sh"
    for path in (dockerfile, ignore, smoke):
        if not path.resolve().is_relative_to(repo):
            message = f"output path leaves the repository: {path}"
            raise ValueError(message)
    pending = [path for path in (dockerfile, ignore, smoke) if not path.exists() and not path.is_symlink()]
    if not pending:
        return []
    contents = {ignore: _IGNORE, smoke: _SMOKE}
    if dockerfile in pending:
        contents[dockerfile] = _dockerfile(repo, project, context, command, health_url)
    written = []
    for path in pending:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as stream:
                stream.write(contents[path])
        except FileExistsError:
            continue
        if path == smoke:
            path.chmod(0o755)
        written.append(path.relative_to(repo))
    return written


def command(args: argparse.Namespace) -> int:
    repo = args.repo.expanduser().resolve()
    project = (repo / args.project).resolve()
    context = (repo / args.context).resolve() if args.context is not None else project
    try:
        written = write(repo, project, context, args.start_command, args.health_url)
    except (OSError, ValueError, TypeError) as error:
        sys.stderr.write(f"docker init: {error}\n")
        return 2
    sys.stdout.write("".join(f"wrote {path}\n" for path in written) or "docker init: existing files preserved\n")
    return 0
