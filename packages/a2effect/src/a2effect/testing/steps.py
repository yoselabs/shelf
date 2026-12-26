from __future__ import annotations

from typing import Protocol

from pytest_bdd import parsers, then

from a2effect.testing import assert_refused


class Outcome(Protocol):
    @property
    def last(self) -> object: ...
    @property
    def error(self) -> dict[str, object] | None: ...


@then(parsers.parse('the call is refused with "{code}"'))
def the_call_is_refused_with(outcome: Outcome, code: str) -> None:
    if outcome.error is None:
        msg = f"expected {code}, the call succeeded: {outcome.last}"
        raise AssertionError(msg)
    assert_refused(outcome.error, code)
