# ui

TypeScript workspace of the factory's web page, one folder per package, like `packages/` for Python.

- `packages/<name>`: the cubes, npm name `@shelf/ui-<name>`, kind `ui-lib`, tagged `ui-<name>-vX.Y.Z`. Each ships its own source and has no build step. `contract` holds the shared types; the other cubes are framework-free.
- `apps/factory`: the page that assembles the cubes (React and Base UI live here only). `pnpm build` writes one `index.html` into `packages/factory-ui`; `pnpm schemas` writes the JSON schemas of the snapshot and event lines there too.

Use one cube from another repository:

    pnpm add "github:yoselabs/shelf#ui-cost-v0.1.0&path:/ui/packages/cost"

Cubes name each other by git ref; the workspace root maps them back to `workspace:*` for local work. In a consumer's vitest, add `test: { server: { deps: { inline: [/@shelf\//] } } }`.

`just ui::lint`, `ui::types`, `ui::test`, `ui::deps`, `ui::arch`, `ui::build-check` and the rest are the gate's node steps for this folder; `pnpm schemas` and `pnpm build` rewrite the page and schemas in `packages/factory-ui`, which the build check refuses to leave stale.

`pnpm lint` (biome on the shelf's floor, `biome.jsonc` extends it) still reports findings in code moved as it was (non-null assertions, nested ternaries, cognitive complexity, descending CSS specificity); `just ui` leaves it out until they are fixed.
