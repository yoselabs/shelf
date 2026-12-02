"""The pure decisions of a prune: who is a candidate, which tests a mutant needs, which candidates to keep."""

from __future__ import annotations

import collections
import fnmatch
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mutation_prune.config import Domains

Lines = set[tuple[str, int]]


@dataclass(frozen=True)
class Selection:
    candidates: list[str]
    kept: list[str]
    owned: list[str]
    stats: dict[str, int]


def norm(item: str) -> str:
    """The node id pytest takes on its command line: xdist's `--dist loadgroup` appends `@<group>`."""
    return re.sub(r"@[\w.-]+$", "", item)


def func_of(item: str) -> str:
    return re.sub(r"\[.*\]$", "", item)


def file_of(item: str) -> str:
    return item.split("::", 1)[0]


def select(domains: Domains, source: str, domain: str, by: dict[str, Lines], passed: dict[str, float]) -> Selection:
    """Candidates (owned unit tests whose lines scenarios or other unit tests also cover), the kept
    selection (every other test reaching the domain), and the owned unit tests that ran green."""
    scen_lines: Lines = set()
    for t, lines in by.items():
        if domains.is_scenario(t):
            scen_lines |= lines
    count: collections.Counter[tuple[str, int]] = collections.Counter()
    unit = {t: v for t, v in by.items() if not domains.is_scenario(t)}
    for v in unit.values():
        count.update(v)
    owner: dict[str, str | None] = {}
    candidates: list[str] = []
    unique_kept: list[str] = []
    file_domain: dict[str, str | None] = {}
    for t, lines in unit.items():
        per: collections.Counter[str] = collections.Counter()
        for f, _ in lines:
            if f not in file_domain:
                file_domain[f] = domains.domain_of_file(source, f)
            owning = file_domain[f]
            if owning:
                per[owning] += 1
        owner[t] = per.most_common(1)[0][0] if per else None
        if owner[t] != domain or t not in passed or domains.skipped(t):
            continue
        unique = [x for x in lines if x not in scen_lines and count[x] == 1]
        (unique_kept if unique else candidates).append(t)
    globs = domains.modules(source, domain)
    reach = {t for t, lines in by.items() if t in passed and any(any(fnmatch.fnmatch(f, g) for g in globs) for f, _ in lines)}
    cand_set = set(candidates)
    kept = sorted(t for t in reach if t not in cand_set)
    owned = sorted(t for t in unit if owner[t] == domain and t in passed and not domains.skipped(t))
    stats = {
        "owned": sum(1 for t in unit if owner[t] == domain),
        "owned_skipped_or_failed": sum(1 for t in unit if owner[t] == domain and (t not in passed or domains.skipped(t))),
        "owned_with_unique_lines": len(unique_kept),
        "candidates": len(candidates),
        "kept_selection": len(kept),
        "kept_scenarios": sum(1 for t in kept if domains.is_scenario(t)),
    }
    return Selection(sorted(candidates), kept, owned, stats)


def covering(tests: list[str], by: dict[str, Lines], file: str, lines: list[int]) -> list[str]:
    """The tests whose coverage reaches one of the mutant's own lines."""
    want = {(file, ln) for ln in lines}
    return sorted(t for t in tests if by.get(t, set()) & want)


def greedy_cover(killers: dict[str, set[str]]) -> dict[str, list[str]]:
    """The few tests that between them kill every mutant: the one killing most first, ties by name."""
    todo = {m for m, ks in killers.items() if ks}
    keep: dict[str, list[str]] = {}
    while todo:
        score: collections.Counter[str] = collections.Counter()
        for m in todo:
            score.update(killers[m])
        best, _ = min(score.items(), key=lambda kv: (-kv[1], kv[0]))
        covered = sorted(m for m in todo if best in killers[m])
        keep[best] = covered
        todo -= set(covered)
    return keep


def credited(status: str, failed: list[str], ran: list[str]) -> set[str]:
    """The tests a mutant run credits with the kill: the failing ones, or every test that ran on a
    hang or a run pytest could not finish (the safe direction for deleting)."""
    if status == "killed":
        return {f for f in failed if f in set(ran)} or set(ran)
    if status in ("timeout", "error"):
        return set(ran)
    return set()


def by_function(mutants: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = collections.defaultdict(list)
    for m in mutants:
        fn, _, num = m.rpartition("__mutmut_")
        out[fn].append(num)
    return {fn: sorted(nums, key=int) for fn, nums in sorted(out.items())}
