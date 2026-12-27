# any-test-results

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`Tests` is `dict[str, tuple[Outcome, float]]`: a test's id to its outcome (`passed`, `failed`, `skipped`) and seconds. A test reported twice keeps the worse outcome (failed over passed over skipped) and the longer time.
`collect(work, probe_dir, output, since)` reads the first source that names any test: the pytest probe's `probe-*.jsonl` in `probe_dir`; else JUnit XML (`probe_dir/*.xml` and reports under `work` modified at or after `since`) plus Jest `jest-*.json` in `probe_dir`; else `from_output(output)`. It then deletes the files in `probe_dir`. A run nothing can be read from gives `{}`.
`from_output(text)` reads `go test -json` events, cargo's `test x ... ok|FAILED|ignored` lines and TAP lines; a go package with a failing event and no failing test of its own is named `<package> (package)`.
Unreadable files and lines are skipped, never an error. `PROBE_PLUGIN` is a pytest plugin's source: with `PROBE_DIR_ENV` set it writes one line per finished test; with `PROBE_ROOT_ENV` set it refuses a pytest run rooted outside that folder.
