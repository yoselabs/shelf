- Package-root `changes/*.md` joins `CHANGELOG.md` as release notes: fragment-only changes select no package suite;
  Markdown under `src/` still selects the package and its dependents. Read auditing probes fragment paths separately from source paths.
