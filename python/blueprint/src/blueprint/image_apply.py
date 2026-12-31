from __future__ import annotations

import re
import subprocess
from datetime import timedelta
from typing import TYPE_CHECKING

from blueprint import (
    cli_args,
    compose_model,
    compose_safety,
    dockerfile_safety,
    exception_cli,
    exception_records,
    image_moves,
    image_placement,
    image_registry,
)
from blueprint.config_at import git_lines
from blueprint.errors import BlueprintError

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import date
    from pathlib import Path

_EXCEPTION_DAYS = 180
_SYNTAX = re.compile(r"^(\s*#\s*syntax\s*=\s*)(\S+)", re.IGNORECASE | re.MULTILINE)
_WORDS = {
    "dockerfile.final_user": "run this image as an administrator",
    "dockerfile.secrets": "keep a possible password or private key in the image build",
    "compose.healthcheck": "run this service without an automatic health check",
    "compose.host_network": "let this service share the server network directly",
    "compose.privileged": "give this service full control of the server",
    "compose.docker_socket": "let this service control other containers on the server",
    "compose.unbound_port": "make this service port reachable on every server network address",
}


def files(repo: Path) -> list[str]:
    return image_placement.dockerfiles(repo)


def plan(repo: Path) -> str:
    unpinned = [
        rel for rel in files(repo) if (found := _SYNTAX.search((repo / rel).read_text(encoding="utf-8"))) and "@sha256:" not in found[2]
    ]
    placement = [f"{e}; {r}" for e, r in image_placement.findings(repo)]
    if unpinned:
        placement.append(f"pin the syntax frontend by digest over HTTPS in {', '.join(unpinned)}, then ask about any image safety finding")
    return "; ".join(placement)


def repair(repo: Path, paths: list[str], resolver: Callable[[str], str] = image_registry.resolve) -> str:
    messages = []
    for rel in paths:
        path = repo / rel
        if path.is_symlink() or not path.resolve().is_relative_to(repo.resolve()):
            messages.append(f"{rel}: refusing an image repair through a symlink or outside the repository")
            continue
        before = path.read_text(encoding="utf-8")
        match = _SYNTAX.search(before)
        if not match or "@sha256:" in match[2]:
            continue
        try:
            digest = resolver(match[2])
        except (OSError, ValueError) as error:
            messages.append(f"{rel}: registry unreachable or could not resolve {match[2]}: {error}; left unchanged")
            continue
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            messages.append(f"{rel}: registry did not return a SHA256 digest; left unchanged")
            continue
        after = before[: match.end(2)] + "@" + digest + before[match.end(2) :]
        path.write_text(after, encoding="utf-8")
        messages.append(f"{rel}: pinned syntax frontend {match[2]} by digest")
    return "\n".join(messages)


def propose(repo: Path, findings: list[tuple[str, str, str]], today: date) -> str:
    docs = exception_records.documents(repo)
    messages = []
    for rule, scope, fix in sorted(set(findings)):
        existing = next(
            (
                r
                for r in exception_records.records(docs)
                if r.data.get("id") == rule and r.data.get("scope") == scope and str(r.data.get("expires", "9999")) >= str(today)
            ),
            None,
        )
        if existing is None:
            args = cli_args.build_parser("").parse_args(
                [
                    "exception",
                    "add",
                    "override",
                    rule,
                    "--scope",
                    scope,
                    "--reason",
                    "Allow time for the agent to repair this image safety finding",
                    "--expires",
                    str(today + timedelta(days=_EXCEPTION_DAYS)),
                ]
            )
            after, _ = exception_cli.prepare_add(repo, args, docs, today)
            exception_records.save(repo, docs, after)
            docs = after
            existing = next(
                r
                for r in exception_records.records(docs)
                if r.data.get("id") == rule and r.data.get("scope") == scope and str(r.data.get("expires", "9999")) >= str(today)
            )
        messages.append(
            f"{scope}: May we {_WORDS[rule]} until {existing.data.get('expires')}? Answer yes or no. "
            f'Yes: blueprint exception yes {existing.id} --said "<owner words>". '
            f"No: blueprint exception no {existing.id}; ask the agent to fix: {fix}. Pending approval excuses nothing."
        )
    return "\n".join(messages)


def findings(repo: Path, paths: list[str]) -> list[tuple[str, str, str]]:
    compose_files = [p for p in git_lines(repo, "ls-files", "-z") if re.search(r"compose[^/]*\.ya?ml$", p)]
    targets = compose_model.targets(repo, compose_model.parse(repo, compose_files))
    result = []
    for error in dockerfile_safety.findings(repo, paths, targets):
        location, rule, fix = error.split(" ", 2)
        result.append((rule.rstrip(":"), location.rsplit(":", 1)[0], fix))
    if compose_files:
        done = compose_safety.check(repo, compose_files)
        for line in done.stdout.splitlines():
            match = re.search(r"override (compose\.\w+) --scope (service:\S+)", line)
            if match:
                result.append((match[1], match[2], line.split("; exception:", 1)[0]))
        if done.returncode and not result:
            raise OSError(done.stderr or done.stdout)
    return result


def run(repo: Path, today: date) -> str:
    moved = image_moves.apply(repo)
    paths = files(repo)
    repaired = repair(repo, paths)
    try:
        questions = propose(repo, findings(repo, paths), today)
    except (OSError, ValueError, subprocess.SubprocessError, BlueprintError) as error:
        questions = f"Image safety could not be checked: {error}; run just images after installing its tools"
    return "\n".join(part for part in (moved, repaired, questions) if part)
