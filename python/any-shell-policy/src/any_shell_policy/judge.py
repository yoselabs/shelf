from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

Rule = Callable[[str, Mapping[str, object]], "Verdict | str | None"]


@dataclass(frozen=True)
class Verdict:
    blocked: bool = False
    reason: str = ""


def judge(rules: Iterable[Rule], tool: str, tool_input: Mapping[str, object]) -> Verdict:
    for rule in rules:
        answer = rule(tool, tool_input)
        verdict = answer if isinstance(answer, Verdict) else Verdict(blocked=True, reason=answer) if answer else Verdict()
        if verdict.blocked:
            return verdict
    return Verdict()
