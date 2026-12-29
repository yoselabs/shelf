# any-fence

**Stop letting a run whose turn has passed write.** A holder takes a claim on a key; any later take on that key fences every earlier
claim, and the writer asks `check(claim)` right before it writes. It answers "is this writer still the newest", never "is the holder alive"
(that is `any-lease`) or "when to retry" (that is `any-work`).

Default view: `Fence(SqliteGenerations(conn))`, `take(key, actor)` for a claim, `check(claim)` before a write.
Opt-ins: `Fence.offline` for a dry run or a test, `stale(claim)` for the reason as text, your own `Generations` store (beads metadata, a file).

```python
import any_fence

fence = any_fence.connect("run.db")             # a SQLite file through sqlite-sidecar
first = fence.take("issue-7", "worker-a")
second = fence.take("issue-7", "worker-b")      # worker-a is fenced from here on
fence.check(second)                              # ok
fence.check(first)                               # raises FencedError("worker-a holds generation 1 of issue-7; generation 2 ...")
```

## Rules

- **Every take bumps the generation**; an older claim never matches again. The bump is one `UPDATE ... RETURNING` in an immediate
  transaction, so two takers never read the same number.
- **A store that cannot be read refuses** (`stale` returns the reason): fail closed.
- **A key the store has no generation for is not refused.**
- **An offline claim** (`Fence.offline`) refuses nothing and reads no store.
- **A `Claim` is made only by `take` or `offline`**; building one by hand raises `TypeError`.

Not a lease: a fenced holder may still be running; the fence stops its writes, nothing stops its process.
