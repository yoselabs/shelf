# rendered by `blueprint gate render` sha256=f30a2fce5a9d8516: never edit
# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it only through a declared override (gate.recipe-shadowing).
# Loose JavaScript and TypeScript: every file no node module's own recipes read passes Biome (pinned in .config/mise.toml).

[arg('scope', pattern='changed|all')]
[group('gate')]
js-lint scope="changed":
    uv run --project python blueprint gate js-lint --scope '{{ scope }}'

# The release gate's form of `js-lint`: every such file, not only the changed ones.
[group('gate')]
js-lint-all: (js-lint "all")
