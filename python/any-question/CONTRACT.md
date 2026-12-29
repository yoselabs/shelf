# any-question

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`Questions(db, table, clock=, ids=)` over a sqlite-store `StoreConnection`; the application's schema holds `questions_ddl(table)` and lists the table in
`revisioned`. A question closes only from AWAITING at its `rev` (ANSWERED, TIMED_OUT, CANCELLED); `answer` and `cancel` raise `NotAwaitingError` when
another writer closed it first, `sweep` skips such a question. `ask` raises `AlreadyAskedError` for a subject that already has an AWAITING question.
`unresumed` lists closed questions whose `resumed` has not been recorded; `resumed` records it once and raises `NotResumableError` otherwise.
