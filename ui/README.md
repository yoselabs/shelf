# ui: TypeScript cubes of the shelf

One pnpm workspace, one folder per package under `packages/`, npm name `@shelf/ui-<name>`, catalog name `ui-<name>` (kind `ui-lib`), tag `ui-<name>-vX.Y.Z`. A package ships its TypeScript source (`"main": "src/index.ts"`); there is no build, the consumer's bundler compiles it.

Here: `just ui` installs, typechecks and tests the workspace. It is not part of `just check` until node and pnpm are pinned in `.config/mise.toml`.

## Consuming

    pnpm add "github:yoselabs/shelf#ui-cost-v0.1.0&path:/ui/packages/cost"

Tested from a clean folder (pnpm 10.28, node 22): the package installs from the git subfolder, and so does its dependency. Under vitest add `test: { server: { deps: { inline: [/@shelf\//] } } }`, since vitest does not compile TypeScript inside node_modules; Vite builds are fine.

## Depending on a sibling

`workspace:*` cannot be installed from a git subfolder, so a package names its sibling by the same git form, pinned to that sibling's tag, and the workspace root links it to the local copy:

- `packages/cost/package.json`: `"@shelf/ui-contract": "github:yoselabs/shelf#ui-contract-v0.1.0&path:/ui/packages/contract"`
- `ui/package.json`: `"pnpm": { "overrides": { "@shelf/ui-contract": "workspace:*" } }`

At release the ref is the sibling's tag (it is a branch name in the first commit only because no tag exists yet).

## Rules

No React or Base UI in a package; CSS through `--yose-*` custom properties; strictness comes from `.config/blueprint/tsconfig.base.json`, which every tsconfig here extends.
