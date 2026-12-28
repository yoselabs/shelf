from __future__ import annotations

import argparse
import os

from gate_runner.gate_lease import DEFAULT_HEAVY_SLOTS, WAIT_LIMIT, default_gate_slots
from gate_runner.steps import HEARTBEAT, STEP_BUDGET, STEP_LIMIT

__all__ = ["steps_parser"]


def _label_pair(text: str) -> tuple[str, str]:
    step, sep, label = text.partition("=")
    if not sep or not step or not label:
        message = f"want STEP=LABEL, got {text!r}"
        raise argparse.ArgumentTypeError(message)
    return step, label


def steps_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    st = sub.add_parser(
        "steps",
        help="run the gate's steps (recipes) at once, with one timing line and the log of each failure",
        epilog="exit codes: 0 every step passed; 1 a check failed; 2 usage; 70 the gate itself failed; 75 the gate slot is held, --wait 0",
    )
    _test_options(st)
    st.add_argument(
        "--step-budget", type=float, default=float(os.environ.get("GATE_STEP_BUDGET") or STEP_BUDGET), help="seconds a step may take"
    )
    st.add_argument(
        "--gate-budget",
        type=float,
        default=float(os.environ["GATE_BUDGET"]) if os.environ.get("GATE_BUDGET") else None,
        help="seconds the gate may take (default $GATE_BUDGET, else measured: the p90 of the last 20 runs of the same steps plus 25%%, "
        "and no warning without 5 such runs)",
    )
    st.add_argument(
        "--step-limit",
        type=float,
        default=float(os.environ.get("GATE_STEP_LIMIT") or STEP_LIMIT),
        help="seconds before a step's whole process tree is stopped (a hang guard; default 3600)",
    )
    st.add_argument(
        "--opens", action="store_true", help="count each step's file opens and process starts (python only; see gate_runner.opens)"
    )
    st.add_argument(
        "--reads", action="store_true", help="judge each step's inputs against the files it read (gate_runner.reads); 1 on UNDER"
    )
    st.add_argument(
        "--gate-slots",
        type=int,
        default=default_gate_slots(os.environ),
        help="gates allowed at once on this box (default $GATE_SLOTS, else 2 where Defender's mdatp is on PATH, else 5; 0: no lease): "
        "one more waits",
    )
    st.add_argument(
        "--heavy-slots",
        type=int,
        default=int(os.environ.get("GATE_HEAVY_SLOTS") or DEFAULT_HEAVY_SLOTS),
        help="heavy steps (the `[heavy]` table of .config/gate-inputs.toml) allowed at once on this box, across gates "
        "(default $GATE_HEAVY_SLOTS, else 2; 0: no lease): another waits",
    )
    st.add_argument(
        "--gate-wait",
        type=float,
        default=float(os.environ.get("GATE_WAIT") or WAIT_LIMIT),
        help="seconds between re-judging a live holder; dead or stale ($GATE_STALE_AFTER, 7200s) ones are overridden",
    )
    st.add_argument("--lease-root", help="the lease folder (default $GATE_LEASE_ROOT, else ~/.cache/gate-leases)")
    st.add_argument(
        "--label",
        action="append",
        default=[],
        type=_label_pair,
        metavar="STEP=LABEL",
        help="print LABEL (`backend:lint`) wherever the gate names STEP; recipes and log files keep the step's name",
    )
    st.add_argument(
        "--invoked-from",
        help="the folder the gate was started in (just: `{{ invocation_directory() }}`): inside a project folder, only its steps run",
    )
    st.add_argument(
        "--wait",
        type=float,
        default=None,
        help="seconds to queue for the gate slot; 0 fails at once with exit 75 when another gate holds it (default: queue while it lives)",
    )
    st.add_argument("--bead", default="", help="the bead this run is for, shown to a gate that waits ($GATE_BEAD)")
    st.add_argument(
        "--heartbeat",
        type=float,
        default=float(os.environ.get("GATE_HEARTBEAT") or HEARTBEAT),
        help="seconds of silence after which a running step is reported as still running (default $GATE_HEARTBEAT, else 30; 0: never)",
    )
    st.add_argument("--plan", action="store_true", help="print what would run for the current changes, and why; run nothing")
    st.add_argument("--all", action="store_true", help="run every step, whatever changed (the release gate)")
    st.add_argument("--repo", default=".", help="the repo whose .config/gate-inputs.toml and changes decide what is skipped")
    st.add_argument("names", nargs="+", metavar="STEP")


def _test_options(st: argparse.ArgumentParser) -> None:
    st.add_argument("--runner", default="just", help="the command run as `RUNNER NAME` for each step (default: just)")
    st.add_argument("--test-step", action="append", default=[], help="test step cancelled by a static failure (repeatable)")
    st.add_argument("--static-step", action="append", default=[], help="lint or type step whose failure cancels tests (repeatable)")
    st.add_argument("--fail-fast", action="store_true", help="on the first failure stop the other steps (reported as not judged)")
