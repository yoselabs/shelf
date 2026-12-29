from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from any_agent._json import record
from any_agent.classify import Outcome, UnsupportedModel, classify
from any_agent.problem import AttemptProblem
from any_agent.protocol import Harness, Summary

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_agent.supervisor import RunOutcome

__all__ = ["AttemptOutcome", "AttemptProblem", "AttemptResult", "Transcript", "attempt_outcome", "finish_attempt"]


@record
class AttemptOutcome:
    state: Literal["done", "failed", "stopped", "interrupted"]
    reason: str = ""
    detail: str = ""
    classification: Outcome | UnsupportedModel | None = None


@record
class Transcript:
    path: str | None = None
    reason: str = "run did not finish"


@record
class AttemptResult:
    outcome: AttemptOutcome
    summary: Summary
    raw: RunOutcome | None = None
    transcript: Transcript = Transcript()
    problems: tuple[AttemptProblem, ...] = ()


def attempt_outcome(raw: RunOutcome, *, harness: str = "") -> AttemptOutcome:
    summary = raw.summary
    facts = summary.facts | {"secret": raw.secret, "net_up": not raw.net, "refusal": summary.refusal}
    if raw.watch.why or raw.stop == "stall":
        facts.update(watchdog=raw.watch.why or "hung", msg=raw.watch.msg)
    why = (
        classify(
            summary.rc,
            summary.vendor,
            summary.stderr,
            raw.timed_out,
            summary.work,
            facts,
            harness=harness,
            rate_limits=summary.rate_limits,
        )
        if summary.check or summary.refusal
        else None
    )
    if raw.stop == "answer" and why and why.reason == "killed" and summary.stands and not raw.timed_out:
        why = None
    if raw.stop in ("caller", "interrupt", "entry_signal", "parent_gone"):
        state = "stopped" if raw.stop == "caller" else "interrupted"
        return AttemptOutcome(state=state, reason=raw.stop, classification=why)
    return AttemptOutcome(
        state="failed" if why else "done", reason=why.reason if why else "", detail=why.detail if why else "", classification=why
    )


def _transcript(harness: Harness, env: dict[str, str], ref: str | None, problems: list[AttemptProblem]) -> Transcript:
    try:
        harness.export(env)
    except Exception as exc:
        problems.append(AttemptProblem(stage="export", error=exc))
        return Transcript(reason=f"export: {exc}")
    try:
        path = harness.transcript(ref)
        if path and Path(path).is_file():
            return Transcript(path=path, reason="")
        return Transcript(reason="harness supplied no existing transcript")
    except Exception as exc:
        problems.append(AttemptProblem(stage="transcript", error=exc))
        return Transcript(reason=f"transcript: {exc}")


def _recover_summary(result: AttemptResult, answer: Callable[[], str] | None, problems: list[AttemptProblem]) -> AttemptResult:
    if not problems:
        return result
    if answer is not None:
        try:
            result.summary.text = answer()
        except Exception as exc:
            problems.append(AttemptProblem(stage="answer", error=exc))
    if result.outcome.state != "done":
        return result
    return replace(
        result,
        outcome=AttemptOutcome(
            state="done" if result.summary.text else "failed",
            reason="" if result.summary.text else "summary",
            detail=str(problems[0].error),
        ),
    )


def finish_attempt(
    harness: Harness,
    execute: Callable[[], RunOutcome],
    env: dict[str, str],
    *,
    answer: Callable[[], str] | None = None,
    persist: Callable[[AttemptResult], None] | None = None,
) -> AttemptResult:
    problems: list[AttemptProblem] = []
    result = AttemptResult(outcome=AttemptOutcome(state="failed", reason="execution"), summary=Summary())
    pending: list[BaseException] = []
    try:
        try:
            raw = execute()
            problems.extend(raw.problems)
            result = replace(result, raw=raw, summary=raw.summary, outcome=attempt_outcome(raw, harness=harness.kind))
            result = _recover_summary(result, answer, problems)
        except Exception as exc:
            problems.append(AttemptProblem(stage="execute", error=exc))
            text = ""
            if answer is not None:
                try:
                    text = answer()
                except Exception as answer_error:
                    problems.append(AttemptProblem(stage="answer", error=answer_error))
            result = replace(
                result,
                summary=Summary(text=text),
                outcome=AttemptOutcome(state="done" if text else "failed", reason="" if text else "execution", detail=str(exc)),
            )
        ref = result.summary.res.get("ref")
        result = replace(result, transcript=_transcript(harness, env, ref if isinstance(ref, str) else harness.evidence.ref, problems))
    except BaseException as exc:
        pending.append(exc)
        result = replace(result, outcome=AttemptOutcome(state="interrupted", reason=type(exc).__name__, detail=str(exc)))
    finally:
        try:
            harness.cleanup()
        except Exception as exc:
            problems.append(AttemptProblem(stage="cleanup", error=exc))
        except BaseException as exc:
            pending.append(exc)
            result = replace(result, outcome=AttemptOutcome(state="interrupted", reason=type(exc).__name__, detail=str(exc)))
    result = replace(result, problems=tuple(problems))
    if persist is not None:
        try:
            persist(result)
        except Exception as exc:
            problems.append(AttemptProblem(stage="persist", error=exc))
            result = replace(result, problems=tuple(problems))
        except BaseException as exc:
            pending.append(exc)
    if pending:
        failures = pending + [problem.error for problem in problems]
        if len(failures) == 1:
            raise failures[0]
        message = "attempt interrupted with finalization failures"
        raise BaseExceptionGroup(message, failures)
    return result
