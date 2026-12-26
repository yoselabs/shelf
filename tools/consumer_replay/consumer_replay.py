#!/usr/bin/env python3
"""Replay a candidate blueprint ref on every real consumer, before its tag: the gate the tag needs (owner ruling 2026-12-22).

For each consumer of `.config/consumer-replay/consumers.toml` (name, project folder; the corpus root is `--root`, default ~/Workspaces):
a throwaway worktree of its `origin/main`, then with the candidate engine: bare `blueprint` (the plan and its digest), `apply --approve
DIGEST`, bare `blueprint` again (the plan must be empty, a shelf pin must sit on the candidate tag), and the consumer's own `just check`.
Any deviation is a flag in the record, `.blueprint-replay/<sha>.json`; the record is green only with no flag on any consumer, and a consumer
that is missing on this machine is a flag, never a skip. `release_blueprint.py tag` refuses a commit without a green record.

Consumers run at the same time, each with its own copy of the candidate clone (so no two share an environment), no more at once than
this box runs gates (`GATE_SLOTS`, else 2 under Defender, else 5); every gate still takes its own lease.

A run of another consumer list (`--config`) writes `<sha>.partial.json`, which the tag never reads. The candidate is never tagged in the
shelf: it is cloned into a scratch folder (declaring the next patch version there when `blueprint-v<version>` already names another
commit), tagged `blueprint-v<version>` there, and a git config in a
scratch `XDG_CONFIG_HOME` rewrites the shelf's github URL (`url.<scratch>.insteadOf`) so `uv lock` and `uv sync` in the consumer fetch the
pin from it. The engine's child processes keep `XDG_CONFIG_HOME`, and drop `GIT_CONFIG_*`, which is why the redirect is a file. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "consumer_smoke"))
import consumer_smoke

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence

SHELF = Path(__file__).resolve().parents[2]
CONFIG = SHELF / ".config" / "consumer-replay" / "consumers.toml"
SHELF_URL = "https://github.com/yoselabs/shelf"
DIGEST = re.compile(r"^Digest: (\w+)$", re.MULTILINE)
PLAN_EMPTY = re.compile(r"^State: (?:current|failing)\b.*^\s+nothing to write$", re.MULTILINE | re.DOTALL)
RECORD_DIR = ".blueprint-replay"
TAIL_LINES = 30
REPLAY_CMD = "python3 -I tools/consumer_replay/consumer_replay.py"


def record_path(repo: Path, sha: str) -> Path:
    return repo / RECORD_DIR / f"{sha}.json"


def write_record(repo: Path, record: Record, *, partial: bool = False) -> Path:
    path = record_path(repo, f"{record['sha']}.partial" if partial else record["sha"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def record_problem(repo: Path, sha: str) -> str | None:
    path = record_path(repo, sha)
    fix = f"fix: `{REPLAY_CMD}` on this commit"
    if not path.is_file():
        return f"release-blueprint: no replay record for {sha[:12]} (owner ruling 2026-12-22: no blueprint tag without a green one); {fix}"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return f"release-blueprint: replay record {path} is not JSON; {fix}"
    if record.get("sha") != sha or record.get("green") is not True:
        flags = [f"{name}: {flag}" for name, result in record.get("consumers", {}).items() for flag in result.get("flags", [])]
        listed = "; ".join(flags) or "not green"
        return f"release-blueprint: replay record for {sha[:12]} is red ({listed}); fix the engine or the consumer, then {fix}"
    return None


IDENTITY = ("-c", "user.name=replay", "-c", "user.email=replay@localhost")


class ConsumerResult(TypedDict):
    steps: list[dict[str, object]]
    flags: list[str]


class Record(TypedDict):
    sha: str
    ref: str
    version: str
    tag: str
    green: bool
    consumers: dict[str, ConsumerResult]
    at: str


@dataclass(frozen=True)
class Consumer:
    name: str
    project: str


@dataclass(frozen=True)
class Candidate:
    path: Path
    sha: str
    version: str
    tag: str


@dataclass(frozen=True)
class Commands:
    engine: Callable[[Candidate], tuple[str, ...]]
    check: tuple[str, ...]
    logs: Path | None = None


def real_commands(logs: Path | None = None) -> Commands:
    return Commands(
        engine=lambda found: (
            *("uv", "run", "--project", str(found.path / "packages" / "blueprint")),
            *("--reinstall-package", "blueprint", "--reinstall-package", "any-knowledge"),
            *("--with", str(found.path / "packages" / "any-knowledge")),
            "blueprint",
        ),
        check=("just", "check"),
        logs=logs,
    )


def load_consumers(config: Path) -> list[Consumer]:
    table = tomllib.loads(config.read_text(encoding="utf-8"))
    return [Consumer(row["name"], row["project"]) for row in table["consumer"]]


@contextmanager
def candidate(shelf: Path, ref: str, scratch: Path) -> Generator[Candidate]:
    sha = consumer_smoke.git(shelf, "rev-parse", f"{ref}^{{commit}}").stdout.strip()
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(shelf), str(scratch)], check=True, capture_output=True, timeout=600)
    consumer_smoke.git(scratch, "checkout", "-q", "--detach", sha)
    manifest = scratch / "packages" / "blueprint" / "pyproject.toml"
    version = str(tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]["version"])
    if _released_elsewhere(scratch, version, sha):
        version = _declare_next(scratch, manifest, version)
    tag = f"blueprint-v{version}"
    consumer_smoke.git(scratch, *IDENTITY, "tag", "-f", "-a", tag, "HEAD", "-m", f"replay of {version}")
    yield Candidate(scratch, sha, version, tag)


def _released_elsewhere(repo: Path, version: str, sha: str) -> bool:
    found = consumer_smoke.git(repo, "rev-parse", "-q", "--verify", f"refs/tags/blueprint-v{version}^{{commit}}", check=False)
    return found.returncode == 0 and found.stdout.strip() != sha


def _declare_next(repo: Path, manifest: Path, version: str) -> str:
    major, minor, patch = (int(part) for part in version.split("."))
    while _released_elsewhere(repo, f"{major}.{minor}.{patch}", ""):
        patch += 1
    after = f"{major}.{minor}.{patch}"
    text = manifest.read_text(encoding="utf-8").replace(f'version = "{version}"', f'version = "{after}"', 1)
    manifest.write_text(text, encoding="utf-8")
    consumer_smoke.git(repo, *IDENTITY, "commit", "-q", "-am", f"replay: declare {after}")
    return after


def redirect_env(xdg: Path, scratch: Path) -> dict[str, str]:
    config = xdg / "git" / "config"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'[url "file://{scratch}"]\n\tinsteadOf = {SHELF_URL}\n\tinsteadOf = {SHELF_URL}.git\n', encoding="utf-8")
    return {"XDG_CONFIG_HOME": str(xdg), "UV_NO_GITHUB_FAST_PATH": "1"}


def redirect_works(env: dict[str, str], found: Candidate, cwd: Path) -> bool:
    done = subprocess.run(
        ["git", "ls-remote", "--tags", SHELF_URL],
        cwd=cwd,
        env={**consumer_smoke.clean_env(), **env},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done.returncode == 0 and found.tag in done.stdout


def _step(name: str, argv: Sequence[str], tree: Path, env: dict[str, str], log: Path | None = None) -> tuple[dict[str, object], str]:
    start = time.monotonic()
    code, out = _run(argv, tree, env)
    step: dict[str, object] = {"name": name, "cmd": " ".join(argv), "exit": code, "seconds": round(time.monotonic() - start, 1)}
    if code:
        step["tail"] = out.splitlines()[-TAIL_LINES:]
        if log is not None:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(out, encoding="utf-8")
            step["log"] = str(log)
            kept = _keep_gate_logs(tree, log.with_suffix(".gate-logs"))
            if kept:
                step["gate_logs"] = str(kept)
    return step, out


def _keep_gate_logs(tree: Path, dest: Path) -> Path | None:
    found = consumer_smoke.git(tree, "rev-parse", "--absolute-git-dir", check=False)
    logs = Path(found.stdout.strip()) / "gate-logs"
    shutil.rmtree(dest, ignore_errors=True)
    if found.returncode or not logs.is_dir():
        return None
    return Path(shutil.copytree(logs, dest, symlinks=True))


def _run(argv: Sequence[str], tree: Path, env: dict[str, str]) -> tuple[int, str]:
    try:
        done = subprocess.run(
            list(argv), cwd=tree, env={**consumer_smoke.clean_env(), **env}, capture_output=True, text=True, check=False,
            timeout=consumer_smoke.TIMEOUT,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return 124, "timed out"
    return done.returncode, done.stdout + done.stderr


def _last_line(out: str) -> str:
    return consumer_smoke.evidence(out).splitlines()[-1] if out.strip() else ""


def _seen(out: str) -> str:
    lines = [line.strip() for line in out.strip().splitlines() if line.strip()]
    return " | ".join(lines[-4:]) if lines else "no output"


def _pin_moved(tree: Path, consumer: Consumer, tag: str) -> bool:
    pyproject = tree / consumer.project / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8") if pyproject.is_file() else ""
    return any(f'tag = "{tag}"' in line for line in text.splitlines() if "yoselabs/shelf" in line)


def _log(logs: Path | None, found: Candidate, consumer: Consumer, name: str) -> Path | None:
    return logs / f"{found.sha}-{consumer.name}-{name}.log" if logs else None


def _replay_tree(tree: Path, consumer: Consumer, found: Candidate, commands: Commands, env: dict[str, str]) -> ConsumerResult:
    steps: list[dict[str, object]] = []
    flags: list[str] = []
    engine = commands.engine(found)

    def go(name: str, argv: Sequence[str]) -> str | None:
        step, out = _step(name, argv, tree, env, _log(commands.logs, found, consumer, name))
        steps.append(step)
        if step["exit"] and name != "plan":
            flags.append(f"{name} exit {step['exit']}: {_last_line(out)}")
            return None
        return out

    first = go("plan", (*engine, "--repo", "."))
    digest = DIGEST.search(first or "")
    if not digest:
        flags.append(f"no digest in the first plan (exit {steps[0]['exit']}), nothing could be approved: {_seen(first or '')}")
        return {"steps": steps, "flags": flags}
    if PLAN_EMPTY.search(first or ""):
        applied = True
    else:
        applied = go("apply", (*engine, "apply", "--approve", digest[1], "--repo", ".")) is not None
        after = go("plan-after", (*engine, "--repo", ".")) if applied else None
        if after is not None and not PLAN_EMPTY.search(after):
            flags.append("plan is not empty after apply")
    if applied:
        if not _pin_moved(tree, consumer, found.tag):
            flags.append(f"no shelf pin moved to {found.tag} in {consumer.project}/pyproject.toml")
        step, out = _step("check", commands.check, tree, env, _log(commands.logs, found, consumer, "check"))
        steps.append(step)
        if step["exit"]:
            flags.append(f"{' '.join(commands.check)} exit {step['exit']}: {_last_line(out)}")
    return {"steps": steps, "flags": flags}


def trusted_paths(tree: Path, found: Candidate) -> str:
    return os.pathsep.join((str(tree.resolve()), str(found.path.resolve())))


def _replay_consumer(consumer: Consumer, root: Path, found: Candidate, commands: Commands, env: dict[str, str]) -> ConsumerResult:
    repo = root / consumer.name
    if not (repo / ".git").exists():
        return {"steps": [], "flags": [f"{consumer.name} not found under {root}: replayed on nothing"]}
    consumer_smoke.git(repo, "fetch", "--quiet", "origin", check=False)
    with tempfile.TemporaryDirectory(prefix="consumer-replay-") as tmp:
        tree = Path(tmp) / "tree"
        consumer_smoke.git(repo, "worktree", "add", "--detach", str(tree), "origin/main")
        try:
            trusted = {**env, "MISE_TRUSTED_CONFIG_PATHS": trusted_paths(tree, found)}
            return _replay_tree(tree, consumer, found, commands, trusted)
        finally:
            consumer_smoke.git(repo, "worktree", "remove", "--force", str(tree), check=False)
            consumer_smoke.git(repo, "worktree", "prune", check=False)


def gate_slots(env: Mapping[str, str], which: Callable[[str], str | None] = shutil.which) -> int:
    if env.get("GATE_SLOTS"):
        return int(env["GATE_SLOTS"])
    return 2 if which("mdatp") else 5


def _replay_apart(consumer: Consumer, root: Path, found: Candidate, commands: Commands, env: dict[str, str]) -> ConsumerResult:
    sys.stdout.write(f"consumer-replay: {consumer.name} ...\n")
    sys.stdout.flush()
    with tempfile.TemporaryDirectory(prefix="consumer-replay-engine-") as tmp:
        own = Path(shutil.copytree(found.path, Path(tmp) / "shelf", symlinks=True, ignore=shutil.ignore_patterns(".venv")))
        return _replay_consumer(consumer, root, replace(found, path=own), commands, env)


def replay(shelf: Path, ref: str, consumers: Sequence[Consumer], root: Path, commands: Commands) -> Record:
    with tempfile.TemporaryDirectory(prefix="consumer-replay-shelf-") as tmp, candidate(shelf, ref, Path(tmp) / "shelf") as found:
        env = redirect_env(Path(tmp) / "xdg", found.path)
        results: dict[str, ConsumerResult] = {}
        if not redirect_works(env, found, Path(tmp)):
            lost = ["the shelf url did not resolve to the candidate clone (insteadOf)"]
            results = {c.name: {"steps": [], "flags": lost} for c in consumers}
        if not results:
            at_once = min(len(consumers), gate_slots(os.environ)) or len(consumers)
            with ThreadPoolExecutor(max_workers=max(at_once, 1)) as pool:
                running = {c.name: pool.submit(_replay_apart, c, root, found, commands, env) for c in consumers}
            results = {name: future.result() for name, future in running.items()}
    green = bool(results) and all(not r["flags"] for r in results.values())
    return {
        "sha": found.sha, "ref": ref, "version": found.version, "tag": found.tag, "green": green, "consumers": results,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--ref", default="HEAD", help="the candidate commit of this shelf (default: HEAD)")
    parser.add_argument("--root", type=Path, default=Path.home() / "Workspaces", help="the consumers' parent folder (default ~/Workspaces)")
    parser.add_argument("--config", type=Path, default=CONFIG, help="the consumer list")
    args = parser.parse_args(argv)
    record = replay(SHELF, args.ref, load_consumers(args.config), args.root, real_commands(SHELF / RECORD_DIR))
    path = write_record(SHELF, record, partial=args.config.resolve() != CONFIG)
    for name, result in record["consumers"].items():
        sys.stdout.write(f"consumer-replay: {name}: {'green' if not result['flags'] else 'FLAGGED'}\n")
        sys.stdout.writelines(f"consumer-replay:   flag: {flag}\n" for flag in result["flags"])
    sys.stdout.write(f"consumer-replay: {'GREEN' if record['green'] else 'RED'} record {path}\n")
    return 0 if record["green"] else 1


if __name__ == "__main__":
    sys.exit(main())
