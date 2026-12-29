# any-repo-detect

**Stop guessing how a repository builds.** Read its files, run nothing, and say how it is installed, built and tested, with the file each answer came from. The repository's own justfile or Makefile recipe beats the language's usual command; the usual one stays as an alternative.

**Default view:** `detect(root)` gives a `Detection` with `install`, `build`, `test` as `Command(argv, source, runner)`.

**Opt-ins:** `which=` to say what is installed (tests pass a fake); `override(...)` to put a person's own commands in.

```python
from pathlib import Path
from any_repo_detect import Given, detect, override

found = detect(Path("checkout"))
if found.test is not None:
    print(found.test.text, "because", found.test.source)
found = override(found, Path("checkout"), Given(test="go test -race ./pkg"))
```

## Rules

- **Reads only.** Nothing is installed or executed; a missing program is named in `missing_tools`.
- **The repo's own recipe wins** (`check`, `test`, `ci` in a justfile; `test`, `check` in a Makefile), through `uv run just` when uv.lock holds rust-just.
- **Evidence, not a guess.** No test command is better than a placeholder (`npm test` that only echoes an error); a folder of projects or a Unity project is explained in `notes`.
- **Nine ecosystems**: python, node (npm, pnpm, yarn, bun; vitest, jest, mocha), rust, go, java, ruby, php, dotnet, elixir; plus unity, which is detected and explained.

## Not here

Running the commands, judging whether the tests can be trusted, picking files to break. `SOURCE_SUFFIXES` is exported so a caller that does that can pick source files per kind.
