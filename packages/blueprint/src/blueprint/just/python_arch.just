# The import graph against the contracts in [tool.importlinter] (pyproject.toml) or `.importlinter`. A violation prints the importing line. Then no two modules may import each other.
# Rendered only when the repo declares contracts: the node twin of this slot is `arch` in the node folder's module (dependency-cruiser).
[group('gate')]
[working-directory('@PY@')]
arch:
    uv run lint-imports --cache-dir {{ justfile_directory() }}/.cache/import_linter
    uv run blueprint gate cycles
