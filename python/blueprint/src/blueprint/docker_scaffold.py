from __future__ import annotations

import json
import re
import shlex
import sys
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from blueprint import image_registry, stack_seam
from blueprint.tools import container_starters

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable
    from pathlib import Path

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


def _dockerfile(repo: Path, project: Path, context: Path, start: tuple[str, str], resolver: Callable[[str], str]) -> str:
    command, health_url = start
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
    stack = next((s for s in stack_seam.LAYOUTS.values() if s.container_manifest and (project / s.container_manifest).is_file()), None)
    if stack is None or stack.container is None:
        message = f"{project} needs a supported service manifest"
        raise ValueError(message)
    text, _ = stack.container(project, repo, prefix, workdir, resolver)
    check = stack.container_probe(health_url)
    return f"""# syntax={container_starters.pin_image("docker/dockerfile:1", resolver)}

{text}WORKDIR {workdir}
COPY --from=build --chown=10001:10001 /app /app
USER 10001:10001
HEALTHCHECK --interval=2s --timeout=5s --start-period=5s --retries=10 CMD {json.dumps(check)}
CMD {json.dumps(argv)}
"""


def write(repo: Path, project: Path, context: Path, start: tuple[str, str], resolver: Callable[[str], str]) -> list[Path]:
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
    contents = {ignore: container_starters.IGNORE, smoke: _SMOKE}
    if dockerfile in pending:
        contents[dockerfile] = _dockerfile(repo, project, context, start, resolver)
    written = []
    for path in pending:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as stream:
                stream.write(contents[path])
        except FileExistsError as error:
            sys.stdout.write(f"preserved {path}: {error}\n")
            continue
        if path == smoke:
            path.chmod(0o755)
        written.append(path.relative_to(repo))
    return written


def command(args: argparse.Namespace, resolver: Callable[[str], str] = image_registry.resolve) -> int:
    repo = args.repo.expanduser().resolve()
    project = (repo / args.project).resolve()
    context = (repo / args.context).resolve() if args.context is not None else project
    try:
        written = write(repo, project, context, (args.start_command, args.health_url), resolver)
    except (OSError, ValueError, TypeError) as error:
        sys.stderr.write(f"docker init: {error}\n")
        return 2
    sys.stdout.write("".join(f"wrote {path}\n" for path in written) or "docker init: existing files preserved\n")
    return 0
