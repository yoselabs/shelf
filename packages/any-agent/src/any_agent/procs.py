import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import field

import stream_proc
from stream_proc import proc_start

from any_agent._json import mutable, record

GRACE_S = 5.0


@record
class Worker:
    pid: int
    pgid: int
    start: str
    boot: str


@record
class Survivor:
    pid: int
    start: str | None


@mutable
class StopReport:
    term_sent: bool = False
    term_delivered: bool = False
    kill_sent: bool = False
    kill_delivered: bool = False
    waited_s: float = 0.0
    survivors: list[Survivor] = field(default_factory=list)
    error: bool = False
    reason: str = ""


def spawn(
    argv: list[str],
    cwd: str | None,
    env: Mapping[str, str],
    *,
    stderr: int = subprocess.PIPE,
    registered: Callable[[Worker], None] | None = None,
) -> tuple[subprocess.Popen[bytes], Worker]:

    def register(identity: stream_proc.OwnedProcess) -> None:
        worker = Worker(pid=identity.pid, pgid=identity.pgid, start=identity.start, boot=identity.boot)
        if registered is not None:
            registered(worker)

    p, identity = stream_proc.popen_registered(argv, registered=register, cwd=cwd, env=env, stderr=stderr)
    return p, Worker(pid=identity.pid, pgid=identity.pgid, start=identity.start, boot=identity.boot)


def stop(p: subprocess.Popen[bytes], grace: float) -> StopReport:
    t0 = time.monotonic()
    rep = StopReport()
    try:
        res = stream_proc.stop_tree_report(p, grace=grace)
    except Exception:  # noqa: BLE001
        rep.error = True
        return rep
    rep.waited_s = round(time.monotonic() - t0, 2)
    rep.term_sent, rep.term_delivered = res.term_sent, res.term_delivered
    rep.kill_sent, rep.kill_delivered = res.kill_sent, res.kill_delivered
    rep.error = res.error
    rep.survivors = [Survivor(pid=c, start=proc_start(c)) for c in res.survivors]
    return rep


def kill_tree(p: subprocess.Popen[bytes], grace: float | None = None) -> StopReport:
    return stop(p, GRACE_S if grace is None else grace)
