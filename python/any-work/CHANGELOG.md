# any-work — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.1.0: new. `Work(db_path, lease_root, *, clock=time.time, rand=random.random, max_attempts=5, backoff_base=30.0, backoff_cap=3600.0)`; `.add(items: Iterable[Item]) -> int` (idempotent, existing keys untouched); `.claim(kind=None) -> Claimed | None`; `.progress() -> Progress`; `.retry_view() -> list[RetryRow]`; `.close()`
- 0.1.0: `Claimed(key, kind, payload, attempts)`: `.finish(failure: Failure | None = None)  # None = ok`, `.release()`, context manager; row written before the flock is released; no `running` status (liveness = any-lease `try_claim` flock)
- 0.1.0: `Failure(kind: Kind, error: str).fp`; `Kind` = transient | permanent | unknown (StrEnum); transient/unknown -> pending with `any_failure_fp.backoff` until `max_attempts`, then quarantined; unknown never permanent; permanent -> permanent; ok -> done
- 0.1.0: `async drain(work, handler, *, concurrency=1, idle_exit_s=30, poll_s=1, kind=None, sleep=asyncio.sleep, clock=time.monotonic)`; handler returns = ok, raises `ClassifiedError(Failure)` = that failure, any other exception = `Failure(UNKNOWN)`
- 0.1.0: table `work(key PK, kind, status, attempts, last_error, fp, next_try_at, priority, payload JSON)`, sqlite-store schema `any-work` v1
- 0.1.0: new `any_work.testing.ManualClock(now=1000.0)`: callable clock, `async sleep(s)` advances it
- 0.2.0: new `.enqueue(items: Iterable[Item], *, bump: bool = False) -> Enqueued` (one transaction; existing keys untouched, with bump an existing pending row moves to a more urgent item priority); `.add(items) -> int` unchanged, now `enqueue(items).new`
- 0.2.0: new `Enqueued(new: int, existing: int, bumped: int, states: dict[str, int])` frozen dataclass, exported; `states` = given keys by final status
- 0.2.0: new `.bump(keys: Iterable[str], priority: int = 0) -> int` (pending rows with priority > `priority` only; returns count moved)
- 0.3.0: BREAKING `Work(..., max_attempts, backoff_base, backoff_cap)` -> `Work(..., retry: RetryPolicy = Exponential(5, 30.0, 3600.0), policies: Mapping[str, RetryPolicy] | None = None)`; new `Exponential(max_attempts, base, cap)`, `Fixed(max_attempts, seconds)`, `NoRetry()`, protocol `RetryPolicy.delay(failed, rand) -> float | None` (None = quarantine); `Item(..., retry: str | None = None)` names a policy, else `kind_retry[kind]`, else `retry`; unknown name -> `UnknownPolicyError` at enqueue
- 0.3.0: new `Work.cancel_key(key) -> Cancelled | CancelRequested | UnknownKey | AlreadyFinal` (pending+unheld -> terminal `cancelled`; held -> flag in table, owner stops the handler; no `running` status); `Status.CANCELLED`; `Progress.by_status` gains `cancelled`; `Claimed.cancel_requested() -> bool`, `Claimed.finish_cancelled()`; a failure after a request ends `cancelled`; a dead owner's flagged key becomes `cancelled` at the next `claim`
- 0.3.0: new `Work.state(key) -> Row | None`, `Work.rows(kind=None, *, limit=None) -> list[Row]`, `Row(key, kind, state, attempts, last_error, priority, next_try_at, cancel_requested)`, `State` (pending | claimed | done | permanent | quarantined | cancelled; `claimed` derived from the flock, never stored), `Work.cancel_requested(key)`
- 0.3.0: `drain(..., idle_exit_s: float | None = 30.0, wake: Wake | None = None, stop: asyncio.Event | None = None)`; `None` never idles out; new `Wake` (`notify()`, `generation`, `next(seen)`); handler runs as a task watched every `poll_s`, cancelled on a cancel request (key -> `cancelled`) or on `stop`/task cancel (key stays pending, no attempt)
- 0.3.0: new `AnyWorkError` root exception; table schema v2 (adds `retry`, `cancel_requested`, status `cancelled`), a v1 table is upgraded in place
