# any-repo-detect

Status: **candidate**. Shape: flexible. Protection is not yet earned by a live consumer.

`detect(root, which=shutil.which)` reads files only and runs nothing. It returns a `Detection`: `kinds` (python, node, rust, go, java, ruby, php, dotnet, elixir, unity, in rule order), `install` (a tuple), `build` and `test` (a `Command` or None), `others` (phase, command) alternatives that lost to a better source, `missing_tools` (first program of each chosen command not found by `which`; a path inside the checkout is not missing), `ci` (up to 12 test-looking `run:` lines of `.github/workflows/*.y*ml`), `notes` and `locked` (False when an ecosystem's install cannot be pinned).
Every `Command` has `argv`, the `source` file or recipe that made it believable, and `runner` (the test framework when known).
The repository's own justfile or Makefile recipe wins over the language's usual command, which stays in `others`. A folder with no marker at the top level but project folders one level down gets a note naming them, and no test command. A Unity project gets a note, and no test command.
`override(found, root, given, which=)` replaces a phase of `Given` with a shell-style string (source "given by hand"); the detected command moves to `others`; an empty string in `Given` leaves the phase alone; `missing_tools` is recomputed.
