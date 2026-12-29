from typing import assert_type, get_args

import pytest
from a2effect.testing import assert_explained

from a2effect import AppError, Outcome, Refused, exit_code, refusal_of, refusal_of_async


class _RootError(AppError, abstract=True):
    kind = "policy"


class _HeldError(_RootError):
    kind = "policy"
    code = "held"
    hint = "answer the question, then restart"
    cli_exit_code = 3


class _GoneError(_RootError):
    kind = "infra"
    code = "gone"
    retryable = True


def _step(fail: bool) -> str:
    if fail:
        msg = "held by a question"
        raise _HeldError(msg)
    return "done"


def test_a_refusal_is_returned_with_its_code_hint_and_exit_code() -> None:
    outcome = refusal_of(lambda: _step(True), _HeldError)
    match outcome:
        case Refused(error=_HeldError()):
            assert (outcome.code, outcome.hint, outcome.exit_code, outcome.retryable) == ("held", _HeldError.hint, 3, False)
            assert outcome.envelope().message == "held by a question"
        case _:
            pytest.fail(f"expected a refusal, got {outcome!r}")


def test_a_result_passes_through_and_exits_zero() -> None:
    outcome = refusal_of(lambda: _step(False), _HeldError)
    assert (outcome, exit_code(outcome)) == ("done", 0)
    assert exit_code(Refused(_GoneError("x"))) == 1


def test_a_typed_outcome_keeps_both_generic_parameters() -> None:
    assert get_args(Outcome[str, _HeldError]) == (str, Refused[_HeldError])
    outcome = refusal_of(lambda: _step(fail=False), _HeldError)
    assert_type(outcome, str | Refused[_HeldError])
    assert outcome == "done"


def test_an_error_not_asked_for_still_raises() -> None:
    with pytest.raises(_HeldError):
        refusal_of(lambda: _step(True), _GoneError)


async def test_async_refusal_and_raise_it() -> None:
    async def fail() -> str:
        msg = "down"
        raise _GoneError(msg)

    outcome = await refusal_of_async(fail(), _GoneError)
    assert isinstance(outcome, Refused)
    with pytest.raises(_GoneError):
        outcome.raise_it()


def test_assert_explained_accepts_hints_and_adapter_text() -> None:
    assert_explained(_RootError, {"gone": "the backend is down; retry later"})


def test_assert_explained_names_the_unexplained_and_the_stale() -> None:
    with pytest.raises(AssertionError, match=r"unexplained error codes: \['gone'\].*\['removed'\]"):
        assert_explained(_RootError, {"removed": "text for an error that no longer exists"})
