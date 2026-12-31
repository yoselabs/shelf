from __future__ import annotations

import fcntl
import json
import os
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, replace
from time import monotonic
from typing import IO, TYPE_CHECKING

from gate_runner.cpu_activity import affinity, inherited_busy, measure
from gate_runner.gate_lease import cpu_share, default_root
from gate_runner.plan import detect, workers

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping
    from pathlib import Path

    from gate_runner.plan import Resources

CLAIM_ENV = "GATE_RUNNER_POOL_CLAIM"
STARTUP_SECONDS = 10.0


def cpu_activity(cache: Path) -> float:
    return measure(cache, affinity())


@dataclass(frozen=True)
class PoolMeasurements:
    activity: Callable[[Path], float] = cpu_activity
    clock: Callable[[], float] = monotonic


@dataclass(frozen=True)
class Pool:
    workers: int
    resources: Resources
    env: Mapping[str, str]


@dataclass(frozen=True)
class _Claim:
    workers: int
    created: float


@contextmanager
def reserve_jobs(
    count: int,
    env: Mapping[str, str],
    say: Callable[[str], None],
    *,
    activity: Callable[[Path], float] = cpu_activity,
    machine: Callable[[], Resources] = detect,
) -> Generator[Pool]:
    with reserve(
        machine(),
        env,
        lambda resources: workers(count, resources, cap=count, per_worker_tests=1),
        say,
        measurements=PoolMeasurements(activity),
    ) as pool:
        yield pool


def _claims(folder: Path) -> dict[str, _Claim]:
    claims: dict[str, _Claim] = {}
    for path in sorted(folder.glob("*.json")):
        with path.open("r+") as probe:
            try:
                fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                row = json.load(probe)
            else:
                path.unlink()
                continue
        if not isinstance(row, dict) or not isinstance(row.get("workers"), int) or not isinstance(row.get("created"), (int, float)):
            message = f"invalid pool claim {path}"
            raise TypeError(message)
        if row["workers"] < 1:
            message = f"invalid worker count in {path}"
            raise ValueError(message)
        claims[path.stem] = _Claim(row["workers"], row["created"])
    return claims


def _claimed_resources(
    resources: Resources,
    env: Mapping[str, str],
    claims: Mapping[str, _Claim],
    warn: Callable[[object], None],
    measurements: PoolMeasurements,
) -> Resources:
    parent = env.get(CLAIM_ENV, "")
    inherited = claims.get(parent)
    try:
        busy = inherited_busy(env, resources.cpus, lambda: measurements.activity(default_root(env) / "pool-claims" / "activity"))
        source = "measured"
    except (OSError, ValueError) as error:
        warn(error)
        busy, source = resources.load, "load"
    now = measurements.clock()
    return replace(
        resources,
        busy=busy,
        source=source,
        claimed=sum(value.workers for key, value in claims.items() if key != parent),
        starting=sum(value.workers for key, value in claims.items() if key != parent and now - value.created < STARTUP_SECONDS),
        fair_share=min(resources.fair_share or resources.cpus, inherited.workers) if inherited is not None else resources.fair_share,
    )


def _write_claim(claim: Path, workers: int, created: float) -> IO[str]:
    held = claim.open("x+", encoding="utf-8")
    succeeded = False
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        json.dump({"pid": os.getpid(), "workers": workers, "created": created}, held)
        held.flush()
        succeeded = True
    finally:
        if not succeeded:
            held.close()
    return held


def _acquire_pool(
    resources: Resources,
    env: Mapping[str, str],
    size: Callable[[Resources], int],
    warn: Callable[[object], None],
    measurements: PoolMeasurements,
) -> tuple[Pool, Path | None, IO[str] | None]:
    folder = default_root(env) / "pool-claims"
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        claims = _claims(folder)
        resources = _claimed_resources(resources, env, claims, warn, measurements)
        count = size(resources)
        child = dict(env)
        claim = None
        held = None
        if env.get(CLAIM_ENV, "") not in claims:
            claim = folder / f"{uuid.uuid4().hex}.json"
            held = _write_claim(claim, count, measurements.clock())
            child[CLAIM_ENV] = claim.stem
        return Pool(count, resources, child), claim, held


@contextmanager
def reserve(
    resources: Resources,
    env: Mapping[str, str],
    size: Callable[[Resources], int],
    say: Callable[[str], None],
    *,
    measurements: PoolMeasurements = PoolMeasurements(),
) -> Generator[Pool]:
    folder = default_root(env) / "pool-claims"
    claim: Path | None = None
    held: IO[str] | None = None
    warned = False

    def warn(reason: object) -> None:
        nonlocal warned
        if not warned:
            say(f"pool: CPU sizing unavailable in lease folder {folder} ({reason}); using load-based sizing")
            warned = True

    share = None
    try:
        share = cpu_share(resources.cpus, env)
        folder.mkdir(parents=True, exist_ok=True)
        pool, claim, held = _acquire_pool(replace(resources, fair_share=share), env, size, warn, measurements)
    except (OSError, ValueError, TypeError) as error:
        warn(error)
        resources = replace(resources, busy=None, claimed=0, starting=0, source="load", fair_share=share)
        pool = Pool(size(resources), resources, env)
    try:
        yield pool
    finally:
        if claim is not None:
            try:
                with (folder / "lock").open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    claim.unlink(missing_ok=True)
            except OSError as error:
                if not warned:
                    say(f"pool: could not release CPU claim {claim}: {error}")
            finally:
                if held is not None:
                    held.close()
