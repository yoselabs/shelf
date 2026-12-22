"""stream-proc — run a child, stream its lines, stop its whole tree and prove it dead.

- :func:`run` — one child in a session of its own; stdout/stderr lines to callbacks, wall and idle
  timeouts, a stop flag; a typed :class:`Result`.
- :func:`stop_tree` — SIGTERM, grace, SIGKILL, a sweep of descendants that left the group, a proof;
  :func:`stop_tree_report` — the same, with a :class:`StopReport` of the signals the kernel took.
- :func:`alive`, :func:`proc_start` — pid-reuse-safe liveness (``/proc`` on Linux, libproc on macOS);
  :func:`table`, :func:`descendants` — the process table (pid, ppid, pgid, uid, rss bytes, start token);
  :func:`group_alive` — is any process in a group; :func:`group_rss` — resident bytes of a group;
  :func:`tree_rss` — of a process and all under it.
- :func:`capture` — a child to its end, one :class:`Captured`: output as exact bytes with a ``.text`` view, exit 124 on a
  timeout, optional ``input`` on stdin, stdin devnull or inherited; :func:`run_inherited` for a child that writes to our stdout/stderr.
- :func:`spawn_detached` — a child in its own session with stdin /dev/null and output appended to a log file, returned at once as
  :class:`Detached` ``(pid, start)``: it outlives the caller and never holds the caller's pipes.
- :func:`spawn_leader` — a child as the leader of a session of its own, with chosen descriptors inherited (``pass_fds``), returned as a
  :class:`MeasuredPopen` that :func:`stop_tree` stops; a signal landing during the spawn stops it.
- :func:`stop_pid`, :class:`PidHandle` — stop a process we did not spawn, only while its start token matches.
- :class:`TermHold`, :func:`popen_held` — a SIGTERM landing during a spawn still stops the child.
- :func:`peak_bytes` — a `wait4` rusage's peak resident set in bytes (the OS's `ru_maxrss` unit lives here).
- :class:`Pump` — the readers, stdin feeder and pipe lifetime of a held ``Popen`` (what :func:`run` and :func:`capture` use).
- :func:`observe_tree` — a registered :class:`OwnedProcess` and its group as alive, gone or unknown (never a name match);
  :meth:`OwnedProcess.leader`, :func:`current_boot`, :func:`this_process`.
- :func:`popen_registered` — the command executes only after a callback durably registered its identity;
  :func:`run_registered` — that gate plus :func:`run`'s supervision, stdin /dev/null, stderr merged into one log.

Stdlib only (``ctypes`` on macOS), POSIX.
"""

from stream_proc.capture import Captured, capture, run_inherited
from stream_proc.detach import Detached, spawn_detached
from stream_proc.errors import StreamProcError
from stream_proc.hold import MeasuredPopen, TermHold, peak_bytes, popen_held
from stream_proc.leader import spawn_leader
from stream_proc.owned import (
    IdentityUnavailableError,
    OwnedProcess,
    ProcessObservation,
    current_boot,
    inspect_process,
    observe_owned,
    observe_tree,
    this_process,
)
from stream_proc.pid import PidHandle, stop_pid
from stream_proc.procfs import Proc
from stream_proc.proctable import alive, descendants, group_alive, group_rss, proc_start, table, tree_rss
from stream_proc.pump import Pump, PumpStuckError
from stream_proc.registered import RegisteredStartUncertainError, popen_registered
from stream_proc.runner import Kind, Result, run, run_registered
from stream_proc.tree import StopReport, stop_tree, stop_tree_report

__all__ = [
    "Captured",
    "Detached",
    "IdentityUnavailableError",
    "Kind",
    "MeasuredPopen",
    "OwnedProcess",
    "PidHandle",
    "Proc",
    "ProcessObservation",
    "Pump",
    "PumpStuckError",
    "RegisteredStartUncertainError",
    "Result",
    "StopReport",
    "StreamProcError",
    "TermHold",
    "alive",
    "capture",
    "current_boot",
    "descendants",
    "group_alive",
    "group_rss",
    "inspect_process",
    "observe_owned",
    "observe_tree",
    "peak_bytes",
    "popen_held",
    "popen_registered",
    "proc_start",
    "run",
    "run_inherited",
    "run_registered",
    "spawn_detached",
    "spawn_leader",
    "stop_pid",
    "stop_tree",
    "stop_tree_report",
    "table",
    "this_process",
    "tree_rss",
]
