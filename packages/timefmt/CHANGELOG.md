# timefmt changelog

## 0.4.0

- add `fmt_utc(epoch) -> "YYYY-MM-DDTHH:MM:SSZ"`, `fmt_utc_human(epoch) -> "YYYY-MM-DD HH:MM:SS UTC"` — pure, fractions floor, no clock/env/local tz (superset, nothing removed)
- add `tests/golden/fmt_dur.json`: the `fmt_dur` golden table as data, for a JS twin to reuse; `fmt_dur` itself is unchanged
- note: task-loop dashboard JS `fmtDur` DIFFERS from `fmt_dur`: one decimal below 10 s (here 7 s), `1m 05s` with a space (here `1m05s`), an `h` tier from 60 min (here minutes, `60m00s`). Python format kept (ADR 0007: no contract change without a stated need); a JS twin must follow the golden table
