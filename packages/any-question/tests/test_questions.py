"""The question's life through its public surface: ask, answer, sweep, resume, and a restart in between."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_question import (
    AlreadyAskedError,
    InvalidAnswerError,
    Kind,
    NotAwaitingError,
    NotResumableError,
    OnTimeout,
    Question,
    Questions,
    State,
    TimeoutAction,
    UnknownQuestionError,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_clock.testing import FakeClock

HOUR = 3600.0


def _state(questions: Questions, question_id: str) -> State:
    found = questions.get(question_id)
    assert found is not None
    return found.state


def ask(
    questions: Questions,
    subject: str = "item-1",
    *,
    kind: Kind = Kind.YES_NO,
    options: tuple[str, ...] = (),
    on_timeout: OnTimeout | None = None,
    within: float = HOUR,
    return_to: str = "doing",
    topic: str = "",
) -> Question:
    return questions.ask(
        subject=subject,
        to="owner",
        text="ship it?",
        kind=kind,
        return_to=return_to,
        within=within,
        on_timeout=on_timeout or OnTimeout.escalate(),
        options=options,
        topic=topic,
    )


def test_ask_stores_everything_the_resume_needs(questions: Questions, clock: FakeClock) -> None:
    asked = ask(questions, topic="gate")
    stored = questions.get(asked.id)
    assert stored == asked
    assert stored is not None
    assert (stored.state, stored.return_to, stored.deadline, stored.topic) == (State.AWAITING, "doing", clock.now + HOUR, "gate")


def test_a_question_must_have_a_positive_deadline_and_choice_needs_options(questions: Questions) -> None:
    for within in (0, -1, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="positive finite"):
            ask(questions, within=within)
    with pytest.raises(ValueError, match="options"):
        ask(questions, kind=Kind.CHOICE)
    with pytest.raises(ValueError, match="options"):
        ask(questions, kind=Kind.TEXT, options=("a",))


def test_a_default_timeout_answer_is_checked_against_the_kind_when_asked(questions: Questions) -> None:
    with pytest.raises(InvalidAnswerError):
        ask(questions, on_timeout=OnTimeout.default("maybe"))
    assert questions.awaiting() == ()


def test_only_a_default_timeout_carries_an_answer() -> None:
    with pytest.raises(ValueError, match="DEFAULT"):
        OnTimeout(TimeoutAction.ABANDON, answer="no")
    with pytest.raises(ValueError, match="DEFAULT"):
        OnTimeout(TimeoutAction.DEFAULT)
    with pytest.raises(ValueError, match="ABANDON"):
        OnTimeout(TimeoutAction.ABANDON)


@pytest.mark.parametrize(
    ("kind", "options", "good", "bad"),
    [
        (Kind.YES_NO, (), "yes", "maybe"),
        (Kind.CHOICE, ("red", "blue"), "blue", "green"),
        (Kind.TEXT, (), "use the cache", "   "),
    ],
)
def test_an_answer_is_validated_against_the_kind_and_a_refusal_keeps_the_question_open(
    questions: Questions, kind: Kind, options: tuple[str, ...], good: str, bad: str
) -> None:
    asked = ask(questions, kind=kind, options=options)
    with pytest.raises(InvalidAnswerError):
        questions.answer(asked.id, bad, "owner")
    assert _state(questions, asked.id) is State.AWAITING
    answered = questions.answer(asked.id, good, "owner")
    assert (answered.state, answered.answer, answered.closed_by) == (State.ANSWERED, good, "owner")


def test_a_question_closes_once(questions: Questions) -> None:
    asked = ask(questions)
    questions.answer(asked.id, "yes", "owner")
    with pytest.raises(NotAwaitingError):
        questions.answer(asked.id, "no", "owner")
    with pytest.raises(NotAwaitingError):
        questions.cancel(asked.id, "owner")
    with pytest.raises(UnknownQuestionError):
        questions.answer("nope", "yes", "owner")


def test_a_subject_has_one_open_question_until_it_closes(questions: Questions) -> None:
    first = ask(questions)
    with pytest.raises(AlreadyAskedError):
        ask(questions)
    assert ask(questions, "item-2").subject == "item-2"
    questions.cancel(first.id, "owner")
    assert ask(questions).id != first.id


def test_the_sweeper_closes_only_expired_questions_and_applies_each_registered_action(questions: Questions, clock: FakeClock) -> None:
    early = ask(questions, "a", on_timeout=OnTimeout.default("no"))
    gave_up = ask(questions, "b", on_timeout=OnTimeout.abandon("not worth waiting"))
    escalated = ask(questions, "c", on_timeout=OnTimeout.escalate())
    late = ask(questions, "d", within=3 * HOUR)
    clock.advance(HOUR - 1)
    assert questions.sweep() == ()
    clock.advance(1)
    swept = questions.sweep()
    assert {q.id for q in swept} == {early.id, gave_up.id, escalated.id}
    by_id = {q.id: q for q in swept}
    assert [(by_id[i].state, by_id[i].answer, by_id[i].on_timeout.action) for i in (early.id, gave_up.id, escalated.id)] == [
        (State.TIMED_OUT, "no", TimeoutAction.DEFAULT),
        (State.TIMED_OUT, None, TimeoutAction.ABANDON),
        (State.TIMED_OUT, None, TimeoutAction.ESCALATE),
    ]
    assert questions.sweep() == ()
    assert [q.id for q in questions.awaiting()] == [late.id]


def test_an_answer_that_lands_before_the_sweeper_wins_and_one_after_it_is_refused(questions: Questions, clock: FakeClock) -> None:
    answered_first = ask(questions, "a")
    swept_first = ask(questions, "b")
    clock.advance(2 * HOUR)
    questions.answer(answered_first.id, "yes", "owner")  # past the deadline, but the sweeper has not run
    assert [q.id for q in questions.sweep()] == [swept_first.id]
    assert _state(questions, answered_first.id) is State.ANSWERED
    with pytest.raises(NotAwaitingError):
        questions.answer(swept_first.id, "yes", "owner")


def test_resume_is_recorded_once_after_the_consumer_acted(questions: Questions) -> None:
    asked = ask(questions, return_to="review")
    with pytest.raises(NotResumableError):
        questions.resumed(asked.id)
    questions.answer(asked.id, "yes", "owner")
    assert [(q.id, q.return_to) for q in questions.unresumed()] == [(asked.id, "review")]
    assert questions.resumed(asked.id).resumed_at is not None
    assert questions.unresumed() == ()
    with pytest.raises(NotResumableError):
        questions.resumed(asked.id)


def test_a_restart_keeps_open_questions_and_the_sweeper_finishes_them(
    questions: Questions, open_questions: Callable[[], Questions], clock: FakeClock
) -> None:
    asked = ask(questions, on_timeout=OnTimeout.default("no"), return_to="doing")
    restarted = open_questions()
    assert restarted.awaiting() == (asked,)
    clock.advance(HOUR)
    restarted = open_questions()
    assert [q.id for q in restarted.sweep()] == [asked.id]
    assert [(q.id, q.answer, q.return_to) for q in open_questions().unresumed()] == [(asked.id, "no", "doing")]


def test_a_crash_between_the_answer_and_the_resume_resumes_again_after_restart(
    questions: Questions, open_questions: Callable[[], Questions]
) -> None:
    asked = ask(questions)
    questions.answer(asked.id, "yes", "owner")
    restarted = open_questions()  # the consumer died before it called resumed()
    assert [q.id for q in restarted.unresumed()] == [asked.id]
    restarted.resumed(asked.id)
    assert open_questions().unresumed() == ()


def test_asking_after_a_restart_issues_a_new_id(questions: Questions, open_questions: Callable[[], Questions]) -> None:
    first = ask(questions, "a")
    second = ask(open_questions(), "b")
    assert first.id != second.id
    assert {q.id for q in open_questions().awaiting()} == {first.id, second.id}


def test_an_abandon_timeout_keeps_its_reason_through_the_sweep(questions: Questions, clock: FakeClock) -> None:
    ask(questions, on_timeout=OnTimeout.abandon("nobody answered"))
    clock.advance(HOUR)
    (swept,) = questions.sweep()
    assert (swept.on_timeout.action, swept.on_timeout.reason) == (TimeoutAction.ABANDON, "nobody answered")
