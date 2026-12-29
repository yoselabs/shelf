# any-question

**Stop hand-rolling "ask the person, die, and come back when they answer".** A question is one durable row: who it is for, the text,
a closed answer kind, a deadline, what to do when the deadline passes, and the `return_to` the suspended work resumes into. Every
question closes: the deadline is required, and a sweeper applies the registered action. An answer is checked against the kind before it is stored.

**Default view:** `questions.ask(...)` then, from anywhere, `questions.answer(id, ...)`; a loop runs `questions.sweep()` and acts on `questions.unresumed()`.

**Opt-ins:** `topic` (your own routing tag, opaque here); `options` for a CHOICE.

```python
import time
from any_clock import NativeIds
from sqlite_store import Schema, Store
from any_question import Kind, OnTimeout, Questions, questions_ddl

schema = Schema(version=1, ddl=questions_ddl("question"), steps={}, name="app", revisioned=frozenset({"question"}))
questions = Questions(Store(schema).connection(path), "question", clock=time.time, ids=NativeIds())

q = questions.ask(subject="item-7", to="owner", text="Ship with the failing gate?", kind=Kind.YES_NO,
                  return_to="needs_review", within=86400, on_timeout=OnTimeout.default("no"))
questions.answer(q.id, "yes", by="owner")          # InvalidAnswerError for "maybe"; the question stays open

for closed in questions.sweep():                    # the sweeper: expired questions close as TIMED_OUT
    ...                                             # ESCALATE / ABANDON: closed.on_timeout.action says what to carry out
for closed in questions.unresumed():                # answered, timed out or cancelled, not yet resumed: survives a restart
    resume(closed.subject, closed.return_to, closed.answer)
    questions.resumed(closed.id)                    # after acting: a crash in between resumes again (at least once)
```

## Rules

- **Kinds are closed:** TEXT (non-blank), CHOICE (one of `options`), YES_NO (`yes` or `no`). A DEFAULT timeout answer is validated when asked.
- **States:** AWAITING, then one of ANSWERED, TIMED_OUT, CANCELLED, each by one compare-and-swap from AWAITING. Of an answer and the
  sweeper racing, one wins; the loser gets `NotAwaitingError` (answer) or is skipped (sweeper). An answer past the deadline still wins until `sweep()` runs.
- **Timeout actions:** ESCALATE, DEFAULT (`OnTimeout.default(answer)`, stores the answer), ABANDON (`OnTimeout.abandon(reason)`). The package records the choice and closes the question; the consumer carries out ESCALATE and ABANDON (yosefactory returned an abandoned item to no state at all, any other timeout to `return_to`).
- **One open question per subject** (a unique index); a second `ask` raises `AlreadyAskedError`.
- **Resume is at least once.** For exactly once, run the resume action through [any-outbox](../any-outbox/README.md).
- `clock` must be wall time that survives a restart (`time.time`), not `time.monotonic`: deadlines are stored on it. Inject an any-clock `FakeClock` in tests.
- Built on [sqlite-store](../sqlite-store/README.md); your schema holds the table (`questions_ddl`), listed in `revisioned`. Single host. Born `candidate`.

## Not here

Notifying the person (nudges, delivery), routing by topic, the app's own suspend and resume of its work, and a history of edits: a closed row is the record.
