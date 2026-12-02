"""The markdown report of a prune run."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReportInput:
    domain: str
    full: bool
    stats: dict[str, int]
    mutants: int
    stage_a: dict[str, int]
    tests_per_mutant_a: float
    k: int
    stage_b: dict[str, int]
    tests_per_mutant_b: float
    lost: int
    keep: dict[str, list[str]]
    keep_functions: int
    delete_functions: list[str]
    verify_lost: int
    left_out: int
    catch_nothing: list[tuple[str, int]]
    survivors_by_function: dict[str, list[str]]
    timings: dict[str, int]


def render(r: ReportInput) -> str:
    mode = "census" if r.full else "-x"
    judged = "every owned unit test" if r.full else "the candidates"
    surviving = (
        f"{sum(len(v) for v in r.survivors_by_function.values())} in {len(r.survivors_by_function)} functions"
        if r.full
        else "run with `--full`"
    )
    lines = [
        f"# prune {r.domain}{' (full)' if r.full else ''}",
        "",
        f"- filter: {r.stats}",
        f"- mutants: {r.mutants}; stage A ({mode}): {r.stage_a}, {r.tests_per_mutant_a} tests per mutant; K = {r.k}",
        f"- stage B: {r.stage_b}, {r.tests_per_mutant_b} tests per mutant; killed by the kept set {r.k - r.lost}/{r.k}; L = {r.lost}",
        f"- keep {r.keep_functions} candidate functions; delete {len(r.delete_functions)} functions",
        f"- verify: lost {r.verify_lost}",
        f"- left out by the clean run: {r.left_out}",
        f"- catch nothing ({judged}): {len(r.catch_nothing)}",
        f"- surviving mutants: {surviving}",
        f"- timings: {r.timings}",
        "",
        "| kept test | mutants only it kills |",
        "|---|---|",
        *[f"| `{t}` | {', '.join(ms[:4])}{' …' if len(ms) > 4 else ''} ({len(ms)}) |" for t, ms in sorted(r.keep.items())],
        "",
        "## Deletable",
        "",
        *[f"- `{f}`" for f in r.delete_functions],
        "",
        f"## Catch nothing: delete or fix ({judged}; ran against a mutant, killed none)",
        "",
        *[f"- `{x}` ({n} mutants)" for x, n in r.catch_nothing],
        "",
        "## Behaviour nothing checks: surviving mutants by function (missing assertions)",
        "",
        *(
            [f"- `{fn}`: {len(nums)} (#{', #'.join(nums)})" for fn, nums in r.survivors_by_function.items()]
            if r.full
            else ["Candidate mode mutates only the candidates' lines; run with `--full`."]
        ),
    ]
    return "\n".join(lines) + "\n"
