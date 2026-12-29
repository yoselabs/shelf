# any-proc — changelog

AI-facing only: one line per contract-shape change, arrow notation. No prose, no rationale
(see the ledger for why). Read this before source/README when reconciling a pin
(agent-loop.md WORKFLOW: RECEIVE).

- 0.9.0: `call(...)` child is a session leader (`start_new_session`); a timeout or an exception unwinding the wait stops its whole tree (`stream_proc.stop_tree`: SIGTERM, `grace`, SIGKILL, proof), not only the direct child; + `call(..., grace=5.0, drain=2.0)`, + `Outcome.survivors: tuple[int, ...] = ()`; the child has no controlling terminal; `call` spawns with `Popen`, no longer `subprocess.run`  ⇒  `any_proc.fakes.install()` answers `any_proc.run.call` itself (reach it as `run.call(...)`), a faked `Outcome.stderr` is `""`; `limits` are applied by a launcher the child execs through (`[sys.executable, '-I', '-c', LIMITED, caps_json, *argv]`, `run.limited(argv, limits)`), not a `preexec_fn`: same pid for the command, a missing command with `limits` → non-zero `Outcome` (stderr names it), not `FileNotFoundError`  ⇐  0.8.0 killed only the direct child, a grandchild survived the timeout
- 0.8.0: + `any_proc.testing.runnable_tool(name, *, timeout=10.0) -> str | None` (path of a host tool that starts `<name> --version` from an empty temp folder, else None); nothing else changed
- 0.7.0: + `any_proc.fakes` (`install() -> ctx[Procs]`, `install_real() -> ctx[Procs]`; `Procs.fake(text, fn)`, `.fake_args(text, fn)`, `.argv`, `.ran(text)`, `.calls`, `.check()`, `.check_spawned()`; `exits`, `appends`, `takes`, `hangs`, `DEFAULTS`, `FOR_EVER`); nothing else changed
- 0.6.0: breaking (types only)  ⇒  `Result.result`, `parse_result()`, `read_args()` `dict[str, Any] | None` ⇒ `dict[str, object] | None`
- 0.3.0: + `any_proc.cpus` (`available_cpus(cgroup_dir=None) -> int`, `host_cpus()`, `cgroup_quota()`, `Cpus(host, quota).available`); nothing else changed
- 0.2.0: `Health("starting")` terminal, `sup.terminal == "starting"`  ⇒  `State.starting`; `start()` returns it, `supervise()` neither kills nor respawns it
- 0.4.0: depends on `stream-proc>=0.10.0,<1`; `user_task_count()` on macOS counts the user's processes from the libproc table, not from `ps -U uid -o pid=` text; same result, no spawn
- 0.5.0: + `any_proc.testing` (`start_child(argv, **popen_kwargs) -> Child`, `kill_group(child, *, grace=10.0)`, `Child`); nothing else changed
