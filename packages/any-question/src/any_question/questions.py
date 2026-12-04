"""The question table: ask, answer, sweep the expired, and resume what was suspended on a closed question."""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING

from any_clock import Ids  # noqa: TC002 - the injected-ids port is this package's declared dependency
from sqlite_store import cas_update

from any_question.model import (
    AlreadyAskedError,
    Kind,
    NotAwaitingError,
    NotResumableError,
    OnTimeout,
    Question,
    State,
    TimeoutAction,
    UnknownQuestionError,
)

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable

    from sqlite_store import StoreConnection

_COLUMNS = (
    "id,subject,topic,asked_to,text,kind,options,return_to,asked_at,deadline,timeout_action,timeout_answer,timeout_reason,"
    "state,answer,closed_by,closed_at,resumed_at,rev"
)
_CLOSED = f"state<>'{State.AWAITING.value}'"


def _question(row: tuple[object, ...]) -> Question:
    def number(value: object) -> float | None:
        return None if value is None else float(str(value))

    def text(value: object) -> str | None:
        return None if value is None else str(value)

    return Question(
        id=str(row[0]),
        subject=str(row[1]),
        topic=str(row[2]),
        to=str(row[3]),
        text=str(row[4]),
        kind=Kind(str(row[5])),
        options=tuple(json.loads(str(row[6]))),
        return_to=str(row[7]),
        asked_at=float(str(row[8])),
        deadline=float(str(row[9])),
        on_timeout=OnTimeout(TimeoutAction(str(row[10])), text(row[11]), text(row[12])),
        state=State(str(row[13])),
        answer=text(row[14]),
        closed_by=text(row[15]),
        closed_at=number(row[16]),
        resumed_at=number(row[17]),
        rev=int(str(row[18])),
    )


class Questions:
    """One question table on a `StoreConnection`; the application's schema holds it (`questions_ddl`), listed in `revisioned`.

    `clock` reads seconds that survive a restart (`time.time`, or an any-clock fake): deadlines are stored on it.
    """

    def __init__(self, db: StoreConnection, table: str, *, clock: Callable[[], float], ids: Ids) -> None:
        if not table.isidentifier():
            message = f"question table name {table!r} is not an identifier"
            raise ValueError(message)
        self.db, self.table, self._clock, self._ids = db, table, clock, ids

    def ask(
        self,
        *,
        subject: str,
        to: str,
        text: str,
        kind: Kind,
        return_to: str,
        within: float,
        on_timeout: OnTimeout,
        options: tuple[str, ...] = (),
        topic: str = "",
    ) -> Question:
        """Store a question that closes within `within` seconds, then suspend `subject` on it and resume at `return_to`.

        Raises ValueError for a CHOICE without options, options on another kind, or a non-positive `within`;
        InvalidAnswerError for a DEFAULT timeout whose answer the kind refuses; AlreadyAskedError when `subject` is already awaiting one.
        """
        if (kind is Kind.CHOICE) != bool(options):
            message = "a CHOICE question needs options and no other kind takes any"
            raise ValueError(message)
        if not (math.isfinite(within) and within > 0):
            message = f"a question must close: within must be a positive finite number of seconds, got {within}"
            raise ValueError(message)
        if on_timeout.answer is not None:
            kind.check(options, on_timeout.answer)
        asked_at = self._clock()
        question = Question(
            id=self._ids.hex(),
            subject=subject,
            topic=topic,
            to=to,
            text=text,
            kind=kind,
            options=options,
            return_to=return_to,
            asked_at=asked_at,
            deadline=asked_at + within,
            on_timeout=on_timeout,
        )
        with self.db.write() as con:
            if con.execute(f"SELECT 1 FROM {self.table} WHERE subject=? AND state=?", (subject, State.AWAITING.value)).fetchone():  # noqa: S608
                message = f"{subject!r} already has a question awaiting an answer"
                raise AlreadyAskedError(message)
            con.execute(
                f"INSERT INTO {self.table}({_COLUMNS}) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL,NULL,0)",
                (
                    question.id,
                    subject,
                    topic,
                    to,
                    text,
                    kind.value,
                    json.dumps(options),
                    return_to,
                    asked_at,
                    question.deadline,
                    on_timeout.action.value,
                    on_timeout.answer,
                    on_timeout.reason,
                    State.AWAITING.value,
                ),
            )
        return question

    def get(self, question_id: str) -> Question | None:
        with self.db.read() as con:
            return self._get(con, question_id)

    def awaiting(self) -> tuple[Question, ...]:
        """Every open question, soonest deadline first."""
        return self._select(f"state='{State.AWAITING.value}' ORDER BY deadline, id")

    def unresumed(self) -> tuple[Question, ...]:
        """Closed questions whose resume `resumed()` has not recorded, oldest close first. This is what a restarted consumer reads."""
        return self._select(f"{_CLOSED} AND resumed_at IS NULL ORDER BY closed_at, id")

    def answer(self, question_id: str, answer: str, by: str) -> Question:
        """Close an open question with an answer its kind accepts; an answer past the deadline still wins until the sweeper runs.

        Raises UnknownQuestionError, InvalidAnswerError (the question stays open) or NotAwaitingError (answered, timed out or cancelled).
        """
        question = self._require(question_id)
        question.kind.check(question.options, answer)
        return self._close(question, State.ANSWERED, answer=answer, by=by)

    def cancel(self, question_id: str, by: str) -> Question:
        """Withdraw an open question. Raises UnknownQuestionError or NotAwaitingError."""
        return self._close(self._require(question_id), State.CANCELLED, answer=None, by=by)

    def sweep(self) -> tuple[Question, ...]:
        """Close every open question past its deadline as TIMED_OUT, and return those this call closed.

        A DEFAULT timeout stores its answer; the consumer reads ESCALATE and ABANDON (with its reason) from `on_timeout`
        of what is returned (or later from `unresumed()`). An answer that lands first wins and its question is skipped.
        """
        now = self._clock()
        closed: list[Question] = []
        for question in self._select(f"state='{State.AWAITING.value}' AND deadline<=? ORDER BY deadline, id", (now,)):
            timed_out = self._try_close(question, State.TIMED_OUT, answer=question.on_timeout.answer, by=None)
            if timed_out is not None:
                closed.append(timed_out)
        return tuple(closed)

    def resumed(self, question_id: str) -> Question:
        """Record that the consumer resumed the subject at `return_to`; call it after acting, so a crash in between resumes again.

        Raises UnknownQuestionError, or NotResumableError when the question is still open or already recorded.
        """
        question = self._require(question_id)
        now = self._clock()
        with self.db.write() as con:
            ours = cas_update(
                con,
                self.table,
                "id",
                question.id,
                question.rev,
                revisioned=frozenset({self.table}),
                where=f"{_CLOSED} AND resumed_at IS NULL",
                resumed_at=now,
            )
        if not ours:
            message = f"question {question_id!r} is open or was already resumed"
            raise NotResumableError(message)
        return self._require(question_id)

    def _select(self, where: str, args: tuple[object, ...] = ()) -> tuple[Question, ...]:
        with self.db.read() as con:
            rows = con.execute(f"SELECT {_COLUMNS} FROM {self.table} WHERE {where}", args).fetchall()  # noqa: S608
        return tuple(_question(row) for row in rows)

    def _get(self, con: sqlite3.Connection, question_id: str) -> Question | None:
        row = con.execute(f"SELECT {_COLUMNS} FROM {self.table} WHERE id=?", (question_id,)).fetchone()  # noqa: S608
        return None if row is None else _question(row)

    def _require(self, question_id: str) -> Question:
        found = self.get(question_id)
        if found is None:
            message = f"no question {question_id!r}"
            raise UnknownQuestionError(message)
        return found

    def _close(self, question: Question, state: State, *, answer: str | None, by: str | None) -> Question:
        closed = self._try_close(question, state, answer=answer, by=by)
        if closed is None:
            message = f"question {question.id!r} is no longer awaiting"
            raise NotAwaitingError(message)
        return closed

    def _try_close(self, question: Question, state: State, *, answer: str | None, by: str | None) -> Question | None:
        """AWAITING to `state` by one compare-and-swap; None when another writer closed it first."""
        now = self._clock()
        with self.db.write() as con:
            ours = cas_update(
                con,
                self.table,
                "id",
                question.id,
                question.rev,
                revisioned=frozenset({self.table}),
                where="state=?",
                where_args=(State.AWAITING.value,),
                state=state.value,
                answer=answer,
                closed_by=by,
                closed_at=now,
            )
        return self._require(question.id) if ours else None
