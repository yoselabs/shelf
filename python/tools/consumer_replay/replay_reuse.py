from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

from tools.release_blueprint import installed_content, release_records

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from replay_model import Consumer, Record


def _current_commit(repo: Path) -> str:
    release_records.git(repo, "fetch", "--quiet", "origin", "+refs/heads/main:refs/remotes/origin/main")
    sha = release_records.git(repo, "rev-parse", "origin/main^{commit}").strip()
    if not release_records.SHA.fullmatch(sha):
        msg = "origin/main is not a commit"
        raise ValueError(msg)
    return sha


def consumer_commits(consumers: Sequence[Consumer], root: Path) -> dict[str, str]:
    commits: dict[str, str] = {}
    for consumer in consumers:
        repo = root / consumer.name
        try:
            commits[consumer.name] = _current_commit(repo)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            msg = f"{consumer.name}: cannot fetch current origin/main: {error}"
            raise ValueError(msg) from error
    return commits


def _consumer_problem(data: dict[str, object], commits: dict[str, str]) -> str | None:
    results = data.get("consumers")
    if not isinstance(results, dict) or set(results) != set(commits) or not commits:
        return "consumer set differs"
    consumer_results: dict[str, object] = results
    for name, sha in commits.items():
        result = consumer_results[name]
        if not isinstance(result, dict):
            return f"{name}: result is not green"
        fields: dict[str, object] = result
        if fields.get("flags") != []:
            return f"{name}: result is not green"
        if fields.get("commit") != sha:
            return f"{name}: origin/main moved or record has no commit"
    return None


def _reuse(repo: Path, ref: str, consumers: Sequence[Consumer], root: Path, execute: Callable[[str], Record]) -> tuple[Record | None, str]:
    why = "no original green trial record"
    head = release_records.git(repo, "rev-parse", f"{ref}^{{commit}}").strip()
    commits = consumer_commits(consumers, root)
    for evidence in release_records.records(repo, ""):
        if evidence.data.get("green") is not True:
            why = f"{evidence.sha}: trial is not green"
            continue
        if "reused_from" in evidence.data:
            why = f"{evidence.sha}: trial was itself reused"
            continue
        why = _consumer_problem(evidence.data, commits) or installed_content.reason(repo, evidence.sha, head) or ""
        if why:
            continue
        sys.stdout.write(f"consumer-replay: checking upgrade to {head} before reusing {evidence.sha}\n")
        checked = execute("upgrade")
        failures = [f"{name}: {flag}" for name, result in checked["consumers"].items() for flag in result["flags"]]
        why = "; ".join(failures) or _consumer_problem(dict(checked), commits) or ""
        if checked["green"] is not True or checked["sha"] != head:
            why = why or "upgrade check did not produce a green result for the requested commit"
        if not why:
            latest = consumer_commits(consumers, root)
            why = next((f"{name}: origin/main moved during upgrade check" for name in commits if commits[name] != latest[name]), "")
        if why:
            break
        checked["reused_from"] = evidence.sha
        sys.stdout.write(f"consumer-replay: green trial reused from {evidence.sha}; upgrade check passed\n")
        return checked, ""
    return None, why


def run(repo: Path, ref: str, consumers: Sequence[Consumer], root: Path, execute: Callable[[str], Record]) -> Record:
    try:
        checked, why = _reuse(repo, ref, consumers, root, execute)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        checked = None
        why = f"cannot prove trial reuse: {error}"
    if checked is not None:
        return checked
    sys.stdout.write(f"consumer-replay: full trial: {why}\n")
    return execute("trial")
