#!/usr/bin/env python3
"""Replay a candidate blueprint ref on a2kay before its tag; name other consumers with --consumer.

For each selected consumer of `.config/consumer-replay/consumers.toml` (the corpus root is `--root`, default ~/Workspaces):
a worktree of its `origin/main`, then with the candidate engine: bare `blueprint` (the plan and its digest), `apply --approve
DIGEST`, bare `blueprint` again (the plan must be empty, a shelf pin must sit on the candidate tag), and the consumer's own `just check`.
Any deviation is a flag in the record, `.blueprint-replay/<sha>.json`; the record is green only with no flag on any consumer, and a consumer
that is missing on this machine is a flag, never a skip. `release_blueprint.py tag` refuses a commit without a green record.

A normal full-config run first seeks an original green trial across worktrees. Installed content, trial tools and configuration must
be identical, and every fetched consumer commit must match. A verification-free upgrade
(plan, apply, empty plan, moved pin) then writes a green record with `reused_from`; any uncertainty runs the full trial.
Successful trial upgrades stay registered under the replay scratch root. The same candidate, consumer commit, tooling and tree content
reuse that upgrade: an empty first plan skips apply and runs pin validation and `just check` using the consumer's existing receipts.
`--fresh` replaces the kept upgrade and forces the full trial. Preview and upgrade-only runs remain throwaway.

Consumers run at the same time, each with its own copy of the candidate clone (so no two share an environment), no more at once than
this box runs gates (`GATE_SLOTS`, else 2 under Defender, else 5); every gate still takes its own lease.

Load is not a verdict: a step over half an hour prints a warning and keeps running, and only the four-hour hang limit stops it (the
engine's own limits are raised to it too). A stopped step is flagged, so the record stays red.

A run of another consumer list (`--config`) writes `<sha>.partial.json`, which the tag never reads. The candidate is never tagged in the
shelf: it is cloned into a scratch folder (declaring the next patch version there when `blueprint-v<version>` already names another
commit), tagged `blueprint-v<version>` there, and a git config in a
scratch `XDG_CONFIG_HOME` rewrites the shelf's github URL (`url.<scratch>.insteadOf`) so `uv lock` and `uv sync` in the consumer fetch the
pin from it. The engine's child processes keep `XDG_CONFIG_HOME`, and drop `GIT_CONFIG_*`, which is why the redirect is a file. Stdlib
and the shelf's own `stream-proc` (loaded from this checkout).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "consumer_smoke"))
from tools.workspace import package_path, repository, workspace_root

sys.path.append(str(package_path(Path(__file__).resolve().parents[2], "blueprint") / "src"))
sys.path.append(str(package_path(Path(__file__).resolve().parents[2], "stream-proc") / "src"))
sys.path.append(str(package_path(Path(__file__).resolve().parents[2], "async-scope") / "src"))
import consumer_smoke
import replay_attribution
import replay_kept
import replay_reuse
import replay_scratch
import replay_trial
import stream_proc
from replay_model import Candidate, Commands, Consumer, ConsumerResult, Kept, Record, Trial

from tools.consumer_replay import starter_trial

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence

SHELF = repository(Path(__file__).resolve().parents[2])
CONFIG = SHELF / ".config" / "consumer-replay" / "consumers.toml"
SHELF_URL = "https://github.com/yoselabs/shelf"
RECORD_DIR = ".blueprint-replay"
TAIL_LINES = 30
STOP_GRACE = 30.0
SLOW_AFTER = consumer_smoke.TIMEOUT
HANG_LIMIT = 8 * SLOW_AFTER
TIMED_OUT = 124
STOPPED = 130
VERIFY_LOGS = "blueprint-verify"
REPLAY_CMD = "python3 -I tools/consumer_replay/consumer_replay.py"


def record_path(repo: Path, sha: str) -> Path:
    return repo / RECORD_DIR / f"{sha}.json"


def write_record(repo: Path, record: Record, *, mode: str = "trial") -> Path:
    suffix = ".preview" if mode == "preview" else ".partial" if mode == "partial" else ""
    path = record_path(repo, record["sha"] + suffix)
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
    results = record.get("consumers")
    if (
        not isinstance(results, dict)
        or set(results) != {"a2kay"}
        or not isinstance(results["a2kay"], dict)
        or results["a2kay"].get("flags") != []
    ):
        return f"release-blueprint: release trial must contain a green a2kay result; {fix}"
    return None


IDENTITY = ("-c", "user.name=replay", "-c", "user.email=replay@localhost")


def real_commands(logs: Path | None = None, *, mode: str = "trial") -> Commands:
    return Commands(
        engine=lambda found: (
            *("uv", "run", "--project", str(package_path(found.path, "blueprint"))),
            *("--reinstall-package", "blueprint", "--reinstall-package", "any-knowledge"),
            *("--with", str(package_path(found.path, "any-knowledge"))),
            *(
                ("python", str(workspace_root(SHELF) / "tools" / "consumer_replay" / "preview_apply.py"))
                if mode in {"preview", "upgrade"}
                else ("blueprint",)
            ),
        ),
        check=("just", "check"),
        logs=logs,
        mode=mode,
    )


def load_consumers(config: Path) -> list[Consumer]:
    table = tomllib.loads(config.read_text(encoding="utf-8"))
    return [Consumer(row["name"], row["project"]) for row in table["consumer"]]


def select_consumers(available: Sequence[Consumer], names: Sequence[str]) -> list[Consumer]:
    by_name = {consumer.name: consumer for consumer in available}
    wanted = list(dict.fromkeys(names or ["a2kay"]))
    if unknown := set(wanted) - by_name.keys():
        msg = f"unknown consumer: {', '.join(sorted(unknown))}"
        raise ValueError(msg)
    return [by_name[name] for name in wanted]


@contextmanager
def candidate(shelf: Path, ref: str, scratch: Path) -> Generator[Candidate]:
    sha = consumer_smoke.git(shelf, "rev-parse", f"{ref}^{{commit}}").stdout.strip()
    consumer_smoke.git(shelf, "clone", "-q", "--no-hardlinks", str(shelf.resolve()), str(scratch.resolve()))
    consumer_smoke.git(scratch, "checkout", "-q", "--detach", sha)
    manifest = package_path(scratch, "blueprint") / "pyproject.toml"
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
    dates = consumer_smoke.git(repo, "show", "-s", "--format=%aI%n%cI", "HEAD").stdout.splitlines()
    subprocess.run(
        ["git", *IDENTITY, "commit", "-q", "-am", f"replay: declare {after}"],
        cwd=repo,
        env={**consumer_smoke.clean_env(), "GIT_AUTHOR_DATE": dates[0], "GIT_COMMITTER_DATE": dates[1]},
        capture_output=True,
        check=True,
        timeout=consumer_smoke.TIMEOUT,
    )
    return after


def redirect_env(xdg: Path, scratch: Path) -> dict[str, str]:
    config = xdg / "git" / "config"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'[url "file://{scratch}"]\n\tinsteadOf = {SHELF_URL}\n\tinsteadOf = {SHELF_URL}.git\n', encoding="utf-8")
    return {"XDG_CONFIG_HOME": str(xdg), "UV_NO_GITHUB_FAST_PATH": "1", "GATE_BACKGROUND": "1"}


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


def run_step(name: str, argv: Sequence[str], tree: Path, env: dict[str, str], kept_by: Kept) -> tuple[dict[str, object], str]:
    start = time.monotonic()
    log = kept_by.log
    before = _verify_marks(tree)
    code, out = run_limited(argv, tree, env, Limit(HANG_LIMIT, stop=kept_by.stop, warn_every=SLOW_AFTER))
    spent = round(time.monotonic() - start, 1)
    step: dict[str, object] = {"name": name, "cmd": " ".join(argv), "exit": code, "seconds": spent, "load": _load()}
    if "processes left running after the stop:" in out:
        step["survivors"] = True
    if code:
        step["tail"] = out.splitlines()[-TAIL_LINES:]
        if log is not None:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(out, encoding="utf-8")
            step["log"] = str(log)
            kept = _keep_gate_logs(tree, log.with_suffix(".gate-logs"), before)
            if kept:
                step["gate_logs"] = str(kept)
    return step, out


def _git_dir(tree: Path, which: str) -> Path | None:
    found = consumer_smoke.git(tree, "rev-parse", "--path-format=absolute", which, check=False)
    return None if found.returncode else Path(found.stdout.strip())


def _verify_marks(tree: Path) -> dict[Path, int]:
    common = _git_dir(tree, "--git-common-dir")
    root = common / "gate-logs" / VERIFY_LOGS if common else None
    if root is None or not root.is_dir():
        return {}
    return {path: path.stat().st_mtime_ns for path in sorted(root.rglob("*")) if path.is_file()}


def _keep_gate_logs(tree: Path, dest: Path, before: Mapping[Path, int]) -> Path | None:
    shutil.rmtree(dest, ignore_errors=True)
    own, common = _git_dir(tree, "--absolute-git-dir"), _git_dir(tree, "--git-common-dir")
    if own and (own / "gate-logs").is_dir():
        shutil.copytree(own / "gate-logs", dest, symlinks=True)
    for path, mark in _verify_marks(tree).items():
        if common and before.get(path) != mark:
            kept = dest / path.relative_to(common / "gate-logs")
            kept.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, kept)
    return dest if dest.is_dir() else None


@dataclass(frozen=True)
class Limit:
    seconds: float
    grace: float = STOP_GRACE
    stop: threading.Event | None = None
    warn_every: float | None = None


def _load() -> str:
    return f"load average {os.getloadavg()[0]:.1f}"


@contextmanager
def _warning_while_slow(what: str, every: float | None) -> Generator[None]:
    if every is None:
        yield
        return
    over = threading.Event()

    def warn() -> None:
        passed = 0.0
        while not over.wait(every):
            passed += every
            sys.stdout.write(f"consumer-replay: WARNING {what} still running after {passed:g}s ({_load()}): slow, not failed\n")
            sys.stdout.flush()

    warner = threading.Thread(target=warn, daemon=True)
    warner.start()
    try:
        yield
    finally:
        over.set()
        warner.join()


def run_limited(argv: Sequence[str], tree: Path, env: dict[str, str], limit: Limit) -> tuple[int, str]:
    if limit.stop is not None and limit.stop.is_set():
        return STOPPED, "the replay is stopping"
    out: list[str] = []
    err: list[str] = []
    with _warning_while_slow(" ".join(argv), limit.warn_every):
        done = stream_proc.run(
            list(argv), cwd=tree, env={**consumer_smoke.clean_env(), **env}, on_stdout=out.append, on_stderr=err.append,
            timeout=limit.seconds, grace=limit.grace, stop=limit.stop,
        )  # fmt: skip
    said = "".join(out) + "".join(err)
    if done.survivors:
        said += f"\nprocesses left running after the stop: {' '.join(map(str, done.survivors))}"
    if done.timed_out == "wall":
        return TIMED_OUT, f"{said}\nstopped by the {limit.seconds:g}s hang limit ({_load()}): not a verdict on the consumer, rerun"
    if done.timed_out == "stopped":
        return STOPPED, f"{said}\nthe replay is stopping"
    return (done.returncode if done.returncode is not None else 128 + (done.signal or 0)), said


def trusted_paths(tree: Path, found: Candidate) -> str:
    return os.pathsep.join((str(tree.resolve()), str(found.path.resolve())))


def _replay_consumer(consumer: Consumer, root: Path, found: Candidate, commands: Commands, env: dict[str, str]) -> ConsumerResult:
    repo = root / consumer.name
    if not (repo / ".git").exists():
        return {"steps": [], "flags": [f"{consumer.name} not found under {root}: replayed on nothing"]}
    consumer_smoke.git(repo, "fetch", "--quiet", "origin", check=False)
    if commands.mode == "trial":
        with replay_kept.slot(repo) as folder:
            if folder is not None:
                return _kept_consumer(repo, folder, Trial(consumer, found, commands, run_step, HANG_LIMIT), env)
    with replay_scratch.scratch() as tmp:
        tree = Path(tmp) / "tree"
        consumer_smoke.git(repo, "worktree", "prune", check=False)
        consumer_smoke.git(repo, "worktree", "add", "--detach", str(tree), "origin/main")
        try:
            commit = consumer_smoke.git(tree, "rev-parse", "HEAD").stdout.strip()
            trusted = {**env, "MISE_TRUSTED_CONFIG_PATHS": trusted_paths(tree, found)}
            trial = Trial(consumer, found, commands, run_step, HANG_LIMIT)
            result = replay_trial.run(tree, trial, trusted)
            result.pop("upgrade_ready", None)
            result["commit"] = commit
            if commands.mode != "upgrade":
                replay_attribution.attribute(repo, commit, result, trial)
            return result
        finally:
            consumer_smoke.git(repo, "worktree", "remove", "--force", str(tree), check=False)
            consumer_smoke.git(repo, "worktree", "prune", check=False)


def _kept_consumer(repo: Path, folder: Path, trial: Trial, env: dict[str, str]) -> ConsumerResult:
    commit = consumer_smoke.git(repo, "rev-parse", "origin/main^{commit}").stdout.strip()
    expected = replay_kept.identity(repo, trial, commit)
    reused = not trial.commands.fresh and replay_kept.valid(folder, repo, expected)
    replay_kept.invalidate(folder)
    tree = folder / "tree"

    def discard() -> None:
        if tree.exists():
            consumer_smoke.git(repo, "worktree", "remove", "--force", str(tree), check=False)
            shutil.rmtree(tree, ignore_errors=True)
        consumer_smoke.git(repo, "worktree", "prune")

    def create() -> None:
        discard()
        consumer_smoke.git(repo, "worktree", "add", "--detach", str(tree), commit)

    keep = False
    try:
        if not reused:
            create()
        trusted = {**env, "MISE_TRUSTED_CONFIG_PATHS": trusted_paths(tree, trial.candidate)}
        result = replay_trial.run(tree, trial, trusted, reused=reused)
        safe = replay_kept.uninterrupted(result)
        if reused and not result.get("upgrade_reused"):
            create()
            result = replay_trial.run(tree, trial, trusted)
        if result.get("upgrade_reused"):
            sys.stdout.write(f"consumer-replay: {trial.consumer.name} upgrade reused\n")
        result["commit"] = commit
        replay_attribution.attribute(repo, commit, result, trial)
        safe = safe and replay_kept.uninterrupted(result)
        if result.pop("upgrade_ready", False) and safe and not (trial.commands.stop and trial.commands.stop.is_set()):
            replay_kept.publish(folder, expected)
            keep = True
        return result
    finally:
        if not keep:
            replay_kept.invalidate(folder)
            discard()


def gate_slots(env: Mapping[str, str], which: Callable[[str], str | None] = shutil.which) -> int:
    if env.get("GATE_SLOTS"):
        return int(env["GATE_SLOTS"])
    return 2 if which("mdatp") else 5


def _replay_apart(consumer: Consumer, root: Path, found: Candidate, commands: Commands, env: dict[str, str]) -> ConsumerResult:
    sys.stdout.write(f"consumer-replay: {consumer.name} ...\n")
    sys.stdout.flush()
    with replay_scratch.scratch() as tmp:
        own = Path(shutil.copytree(found.path, Path(tmp) / "shelf", symlinks=True, ignore=shutil.ignore_patterns(".venv")))
        try:
            return _replay_consumer(consumer, root, replace(found, path=own), commands, env)
        except (OSError, subprocess.SubprocessError, UnicodeError, ValueError) as error:
            return {"steps": [], "flags": [f"replay of {consumer.name} failed: {error}"]}


def replay(shelf: Path, ref: str, consumers: Sequence[Consumer], root: Path, commands: Commands) -> Record:
    stop = commands.stop or threading.Event()
    commands = replace(commands, stop=stop, logs=commands.logs or shelf / RECORD_DIR)
    with replay_scratch.scratch() as tmp, candidate(shelf, ref, Path(tmp) / "shelf") as found:
        env = redirect_env(Path(tmp) / "xdg", found.path)
        results: dict[str, ConsumerResult] = {}
        if not redirect_works(env, found, Path(tmp)):
            lost = ["the shelf url did not resolve to the candidate clone (insteadOf)"]
            results = {c.name: {"steps": [], "flags": lost} for c in consumers}
        if not results:
            at_once = min(len(consumers), gate_slots(os.environ)) or len(consumers)
            with ThreadPoolExecutor(max_workers=max(at_once, 1)) as pool:
                waiting = {c.name: pool.submit(_replay_apart, c, root, found, commands, env) for c in consumers}
                try:
                    results = {name: future.result() for name, future in waiting.items()}
                finally:
                    if len(results) < len(waiting):
                        pool.shutdown(wait=False, cancel_futures=True)
                        stop.set()
    for result in results.values():
        result["causes"] = result.get("causes") or [{"failure": flag, "cause": "unknown"} for flag in result["flags"]]
    green = bool(results) and all(not r["flags"] for r in results.values())
    return {
        "sha": found.sha, "ref": ref, "version": found.version, "tag": found.tag, "green": green, "consumers": results,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }  # fmt: skip


def _interrupt(_number: int, _frame: object) -> None:
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--ref", default="HEAD", help="the candidate commit of this shelf (default: HEAD)")
    parser.add_argument("--root", type=Path, default=Path.home() / "Workspaces", help="the consumers' parent folder (default ~/Workspaces)")
    parser.add_argument("--config", type=Path, default=CONFIG, help="the consumer list")
    parser.add_argument("--consumer", action="append", default=[], help="consumer to trial (repeatable; default: a2kay)")
    parser.add_argument("--starter", action="store_true", help="also trial new Python and Node services from init through their gates")
    parser.add_argument("--fresh", action="store_true", help="replace any kept upgrade and force a full trial")
    parser.add_argument(
        "--preview", action="store_true", help="apply without verification; force non-test gate steps without a gate test slot"
    )
    args = parser.parse_args(argv)
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, _interrupt)
    available = load_consumers(args.config)
    try:
        consumers = (
            select_consumers(available, args.consumer)
            if args.consumer or (args.config.resolve() == CONFIG and not args.preview)
            else available
        )
    except ValueError as error:
        parser.error(str(error))
    full = args.config.resolve() == CONFIG and [c.name for c in consumers] == ["a2kay"]

    def execute(mode: str) -> Record:
        commands = replace(real_commands(SHELF / RECORD_DIR, mode=mode), fresh=args.fresh, config=args.config)
        return replay(SHELF, args.ref, consumers, args.root, commands)

    if args.starter:
        with replay_scratch.scratch() as scratch, candidate(SHELF, args.ref, Path(scratch) / "shelf") as found:
            env = starter_trial.build_env(os.environ, redirect_env(Path(scratch) / "xdg", found.path))
            env["MISE_TRUSTED_CONFIG_PATHS"] = str(found.path)
            starter_trial.run(Path(scratch) / "new-python", real_commands().engine(found), env)
            starter_trial.node(Path(scratch) / "new-node", real_commands().engine(found), env)

    if not args.preview and not args.fresh and full:
        record = replay_reuse.run(SHELF, args.ref, consumers, args.root, execute)
    else:
        reason = "preview requested" if args.preview else "--fresh requested" if args.fresh else "custom consumer list"
        sys.stdout.write(f"consumer-replay: {'preview' if args.preview else 'full trial'}: {reason}\n")
        record = execute("preview" if args.preview else "trial")
    record_mode = "preview" if args.preview else "trial" if full else "partial"
    path = write_record(SHELF, record, mode=record_mode)
    for name, result in record["consumers"].items():
        sys.stdout.write(f"consumer-replay: {name}: {'green' if not result['flags'] else 'FLAGGED'}\n")
        sys.stdout.writelines(f"consumer-replay:   flag: {flag}\n" for flag in result["flags"])
        sys.stdout.writelines(f"consumer-replay:   {cause['failure']}: {cause['cause']}\n" for cause in result.get("causes", []))
    sys.stdout.write(f"consumer-replay: {'GREEN' if record['green'] else 'RED'} record {path}\n")
    return 0 if record["green"] else 1


if __name__ == "__main__":
    sys.exit(main())
