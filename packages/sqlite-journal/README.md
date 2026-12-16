# sqlite-journal

**Stop losing a workflow run's finished stages when the process dies.** Each finished stage is one row, written in the same
transaction that first checks the writer still holds its turn, so a killed run resumes from its rows and a stale one writes nothing.

Default view: `SqliteJournal(path)` is an `any_pipeline.Journal`: `await journal.append(entry, guard=...)`, `await journal.read(run)`.
Opt-ins: pass an open `sqlite3.Connection` instead of a path to share one file with other tables (the fence's, say).

```python
import any_fence
from any_pipeline import Entry, fingerprint
from sqlite_journal import SqliteJournal

fence = any_fence.connect(str(path))            # the same file is fine
claim = fence.take("run-7", "worker-a")
journal = SqliteJournal(path)
await journal.append(Entry("run-7", fingerprint("plan", "1", task), "plan text", now), guard=lambda: fence.check(claim))
await journal.read("run-7")                # entries, oldest first
```

`guard` runs inside `BEGIN IMMEDIATE`: when it raises (`FencedError`), the insert never happens and the exception reaches the caller.
Calls run in a worker thread, one at a time per journal. Adapter contract: `await any_pipeline.check_journal(make)` passes.
