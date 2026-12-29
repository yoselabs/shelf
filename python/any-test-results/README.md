# any-test-results

**Stop parsing every test tool's output yourself.** Which tests passed, failed or were skipped in a run, read from what the run leaves behind, so a verdict can name tests instead of resting on an exit code.

**Default view:** `collect(work, probe_dir, output, since)` gives `{test id: (Outcome, seconds)}`, or `{}` when nothing could be read.

**Opt-ins:** none. The sources are tried in a fixed order and the first that names a test wins.

```python
from pathlib import Path
from any_test_results import PROBE_DIR_ENV, PROBE_PLUGIN, PROBE_ROOT_ENV, Outcome, collect

plugin = Path("plugin")
plugin.mkdir()
(plugin / "test_results_probe.py").write_text(PROBE_PLUGIN, encoding="utf-8")
env = {
    **base_env,
    PROBE_DIR_ENV: str(probe),
    PROBE_ROOT_ENV: str(work),
    "PYTEST_ADDOPTS": "-p test_results_probe",
    "PYTHONPATH": str(plugin),
}
tests = collect(work, probe, captured_output, started_at)
failed = {name for name, (outcome, _) in tests.items() if outcome is Outcome.FAILED}
```

## Rules

- **Structured before text.** The probe file wins over JUnit and Jest, which win over parsing output. Output is read only when no file named a test.
- **The worse outcome wins.** A teardown failure after a pass makes the test failed; the longer time is kept.
- **A bad file is not an error.** Unparsable JSON, XML or lines are skipped.
- **The probe folder is emptied** by each `collect`, so the next run starts clean.
- **Only runs inside the checkout count.** The probe plugin refuses a pytest started from outside `PROBE_ROOT_ENV` (a test that runs pytest itself).

## Not here

Running the test command, choosing the tool's flags to make it write a report, deciding what a failing set means.
