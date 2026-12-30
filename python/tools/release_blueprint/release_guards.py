from __future__ import annotations

import hashlib
import re
import sys
import time

from gate_runner_python.graph import workspace_root

from tools.release_blueprint import release_blueprint as rb
from tools.release_blueprint import release_records, suite_reuse
from tools.release_blueprint.release_context import Release, ReleaseStopError

_TAIL_LINES = 20


def verdict_moves(output: str) -> tuple[list[str], list[str]]:
    moved: dict[str, list[str]] = {}
    unjudged: list[str] = []
    repo = ""
    for line in output.splitlines():
        if line.startswith("  "):
            if " -> " in line:
                moved.setdefault(repo, []).append(line.strip())
            continue
        repo = line.split(":", 1)[0]
        if "not judged" in line:
            unjudged.append(line)
    return [f"{repo}: {'; '.join(sorted(lines))}" for repo, lines in sorted(moved.items())], unjudged


def judge_corpus(output: str, accepted: str | None, release: Release) -> None:
    moved, unjudged = verdict_moves(output)
    if unjudged:
        msg = "corpus-diff: " + "; ".join(unjudged)
        raise ReleaseStopError(msg)
    digest = hashlib.sha256("\n".join(sorted(moved)).encode()).hexdigest()[:12]
    if moved and accepted != digest:
        listed = "\n".join(f"  {line}" for line in moved)
        fix = f"fix each false positive, name the real ones in the CHANGELOG, then rerun with --accept-moves {digest}"
        msg = f"corpus-diff: verdict changes:\n{listed}\n{fix}"
        raise ReleaseStopError(msg)
    if moved:
        path = rb.blueprint_file(release.repo, rb.CHANGELOG)
        text = path.read_text(encoding="utf-8")
        section = re.search(rf"^## {re.escape(release.version)}[ \t]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
        affected: list[str] = re.findall(r"Affected repos:[^\n]*", section[1] if section else "", re.IGNORECASE)
        names = sorted({line.split(":", 1)[0] for line in moved})
        if missing := [name for name in names if not re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", "\n".join(affected))]:
            msg = f"corpus-diff: CHANGELOG {release.version} needs Affected repos: {', '.join(missing)}"
            raise ReleaseStopError(msg)
        release.record.deviations.extend(f"accepted verdict change: {line}" for line in moved)


def run_guard(release: Release, name: str, argv: list[str], accepted: str | None) -> None:
    log = release.repo / release_records.DIRECTORY / f"release-{name}.log"
    sys.stdout.write(f"release: {name} ... (log {log})\n")
    sys.stdout.flush()
    start = time.monotonic()
    cwd = release.repo if name == "check-all" else workspace_root(release.repo)
    code = release.run(argv, cwd, log)
    output = log.read_text(encoding="utf-8", errors="surrogateescape") if log.is_file() else ""
    seconds = time.monotonic() - start
    result: dict[str, object] = {"name": name, "exit": code, "seconds": seconds, "log": str(log), "output": output}
    release.record.steps.append(result)
    release.record.deviations.extend(line for line in output.splitlines() if "reused" in line or "not recorded" in line)
    if name == "consumer-smoke":
        release.record.smoke["a2kay"] = result
        release.record.deviations.extend(line for line in output.splitlines() if "FINDING" in line or "finding(s)" in line)
    if name == "corpus-diff":
        moved, _ = verdict_moves(output)
        release.record.corpus_diff = {"summary": output, "changes": moved}
        release.record.deviations.extend(line for line in output.splitlines() if "not on this machine:" in line)
    if name == "check-all":
        release.record.check_all = result
    if code:
        tail = "\n".join(output.splitlines()[-_TAIL_LINES:])
        msg = f"{name}: exit {code}, log {log}\n{tail}"
        raise ReleaseStopError(msg)
    if name == "corpus-diff":
        judge_corpus(output, accepted, release)
    sys.stdout.write(f"release: ok {name} ({time.monotonic() - start:.0f}s)\n")


def guard(release: Release, name: str, argv: list[str], accepted: str | None) -> None:
    if name == "check-all":
        start = time.monotonic()
        source = suite_reuse.run(release.repo, release.tag, lambda step, command: run_guard(release, step, command, accepted))
        if source is not None:
            release.record.check_all = {"status": "reused", "source": source, "seconds": time.monotonic() - start}
            release.record.deviations.append(f"check-all reused from {source}: lock-check and version-consistency passed")
    else:
        run_guard(release, name, argv, accepted)
