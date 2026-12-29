# any-stall

**Stop hand-writing "is the loop still getting anywhere?".** A loop can run green and produce nothing; an error check never
sees it. This asks the other question: did any turn advance in the last `window_s` seconds? When none did, it says whether the
quiet is **starved** (every turn found nothing to do: healthy) or **broken** (work existed and nothing advanced, or nobody
reported). Stdlib only, no I/O, time is injected.

Default view: `verdict()` returns a `Verdict` with a `Health` (ok, starved, broken or unknown), the mark counts in the window and the last advance.
Opt-ins: none. `Stall` takes `window_s` and a clock; `assess` takes your own readings.

```python
import time
from any_stall import Mark, Stall

stall = Stall(time.monotonic, window_s=3600)
stall.advanced()                  # or stall.idle() (nothing to do), stall.stuck() (work existed, nothing advanced)
verdict = stall.verdict()         # Verdict(health=Health.OK, advanced=1, idle=0, stuck=0, last_advance_at=...)
if verdict.alarming:              # only Health.BROKEN
    ...
```

Health: `OK` (something advanced), `STARVED` (only idle marks, quiet by design), `BROKEN` (a stuck mark, or no mark at all in a
full window), `UNKNOWN` (watched for less than one window and nothing advanced yet). One stuck mark among idle ones is `BROKEN`.
`assess(readings, now=, window_s=, watching_since=)` is the same judgement as a pure function over your own `Reading(at, mark)`
records (read from a file, a table), when you keep the record yourself.

Not a circuit breaker ([any-breaker](../any-breaker/README.md) reacts to failures, this reacts to their absence of progress),
not a lease or a process supervisor. A bad `window_s` (not positive and finite) raises `ValueError`.
