"""Run mutants against tests: one pytest process per mutant, a result cache, and what counts as a kill."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from content_digest import digest, digest_bytes

from mutation_prune.selection import file_of, norm

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

# pytest's own exit codes: 0 passed, 1 tests failed, 2 interrupted, 3 internal error, 4 usage, 5 none.
# Only 1 is a kill: a timeout or a collection error says the run did not finish, not that a test caught the mutant.
KILL = 1


@dataclass(frozen=True)
class MutantResult:
    status: str  # killed | survived | timeout | error | no tests
    failed: list[str]
    ran: int


def log(msg: str) -> None:
    sys.stdout.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    sys.stdout.flush()


def run_logged(cmd: list[str], cwd: Path, env: Mapping[str, str], out: Path, timeout: float) -> int:
    """Run `cmd` with its output in the file `out`; a run past `timeout` seconds is stopped and reported as exit 124."""
    log(f"$ {' '.join(cmd[:8])}{' ...' if len(cmd) > 8 else ''}  (cwd {cwd})")
    with out.open("w", encoding="utf-8") as fh:
        try:
            return subprocess.run(cmd, cwd=cwd, env=dict(env), stdout=fh, stderr=subprocess.STDOUT, check=False, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return 124


def pytest_cmd(tests: list[str], marks: str, basetemp: str, *, stop_first: bool) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-rfE",
        "-p",
        "no:cov",
        "-p",
        "no:cacheprovider",
        "-p",
        "no:randomly",
        "-o",
        "addopts=--strict-markers",
        "--basetemp",
        basetemp,
    ]
    if marks:
        cmd += ["-m", marks]
    return [*cmd, *(["-x"] if stop_first else []), *tests]


def run_mutant(
    tree: Path,
    mutants_src: Path,
    mutant: str,
    tests: list[str],
    *,
    marks: str,
    timeout: float,
    stop_first: bool,
    env: Mapping[str, str],
    tmp_root: str | None = None,
) -> tuple[str, list[str]]:
    """Status (killed, survived, timeout, error) and the tests that failed, with `mutant` live.

    `tree` is where pytest runs; `mutants_src` goes on PYTHONPATH so the mutated sources shadow the originals.
    """
    tmp = tempfile.mkdtemp(prefix="m-", dir=tmp_root)
    child_env = {
        **env,
        "MUTANT_UNDER_TEST": mutant,
        "PYTHONPATH": str(mutants_src),
        "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": tmp,
    }
    try:
        p = subprocess.run(
            pytest_cmd(tests, marks, f"{tmp}/pt", stop_first=stop_first),
            cwd=tree,
            env=child_env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "timeout", []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = re.findall(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$", p.stdout, re.MULTILINE)
    if p.returncode == KILL:
        return "killed", failed
    if p.returncode == 0:
        return "survived", []
    return "error", [f"exit {p.returncode}: {p.stdout[-300:]}"]


def junit_ids(path: Path, root: Path) -> list[tuple[str, ET.Element]]:
    out: list[tuple[str, ET.Element]] = []
    for tc in ET.parse(path).getroot().iter("testcase"):  # noqa: S314 — pytest's own junit file
        cls, name = tc.get("classname", ""), tc.get("name", "")
        # classname is dotted: tests.routers.test_x[.Class]; rebuild the node id.
        parts = cls.split(".")
        for i in range(len(parts), 0, -1):
            p = "/".join(parts[:i]) + ".py"
            if (root / p).exists():
                out.append((norm("::".join([p, *parts[i:], name])), tc))
                break
    return out


def junit_passed(path: Path, root: Path) -> dict[str, float]:
    return {
        t: float(tc.get("time", "0")) for t, tc in junit_ids(path, root) if not any(ch.tag in ("failure", "error", "skipped") for ch in tc)
    }


def tests_hash(tests_root: Path, tests_dir: str) -> dict[str, str]:
    return {str(p.relative_to(tests_root)): digest_bytes(p.read_bytes()) for p in sorted((tests_root / tests_dir).rglob("*.py"))}


def cache_key(diff: str, tests: list[str], file_hash: dict[str, str], *, stop_first: bool) -> str:
    return digest([diff, tests, sorted({file_hash.get(file_of(t), "") for t in tests}), stop_first], length=24)


def _from_cache(raw: dict[str, object]) -> MutantResult:
    return MutantResult(str(raw["status"]), [str(x) for x in cast("list[object]", raw["failed"])], cast("int", raw["ran"]))


def run_stage(
    tag: str,
    jobs: dict[str, list[str]],
    *,
    diffs: dict[str, str],
    durations: dict[str, float],
    cache_file: Path,
    file_hash: dict[str, str],
    workers: int,
    stop_first: bool,
    runner: Callable[[str, list[str], float, bool], tuple[str, list[str]]],
) -> dict[str, MutantResult]:
    """Run every mutant in `jobs` against its tests in parallel, with a per-mutant result cache.

    The cache key is the mutant's diff, its tests and their files, so a repeat re-runs only what changed.
    """
    cache: dict[str, dict[str, object]] = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    results: dict[str, MutantResult] = {}
    todo: list[tuple[str, list[str], str]] = []
    for m, tests in jobs.items():
        if not tests:
            results[m] = MutantResult("no tests", [], 0)
            continue
        k = cache_key(diffs[m], tests, file_hash, stop_first=stop_first)
        if k in cache:
            results[m] = _from_cache(cache[k])
        else:
            todo.append((m, tests, k))
    log(f"stage {tag}: {len(jobs)} mutants, {len(todo)} to run, {len(jobs) - len(todo)} cached")
    t0, done = time.monotonic(), 0

    def one(job: tuple[str, list[str], str]) -> tuple[str, str, MutantResult]:
        m, tests, k = job
        timeout = 60 + 10 * sum(durations.get(t, 1.0) for t in tests)
        status, failed = runner(m, tests, timeout, stop_first)
        return m, k, MutantResult(status, failed, len(tests))

    with ThreadPoolExecutor(workers) as ex:
        for fut in as_completed([ex.submit(one, j) for j in todo]):
            m, k, r = fut.result()
            results[m] = r
            cache[k] = {"status": r.status, "failed": r.failed, "ran": r.ran}
            done += 1
            if done % 200 == 0:
                cache_file.write_text(json.dumps(cache), encoding="utf-8")
                log(f"stage {tag}: {done}/{len(todo)} in {time.monotonic() - t0:.0f}s")
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(cache), encoding="utf-8")
    return results
