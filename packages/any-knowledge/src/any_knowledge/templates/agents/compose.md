# Compose conventions

Stack: compose (Docker Compose files). Gate: `just check`.

## Tools per role

| role | tool | configured in |
|---|---|---|
| types | `docker compose -f <file> config --no-interpolate -q` per file: Docker's own schema check, no daemon, no env needed | the gate recipe |
| linter | dclint `--max-warnings 0` (its default exit is 0 on warnings) | `.dclintrc`, each disabled rule with a reason |
| dependencies | every `image:` is `name:tag@sha256:<digest>`: the tag for people, the digest for the machine | the gate recipe |
| spelling | typos with a committed config | `typos.toml` |
| hooks | prek: config check, dclint and the digest check on staged compose files | [gate.md](gate.md) |

Dockerfiles beside them → hadolint (the dockerfile stack's row), not here.

## Rules

- Pin each image by tag + digest; bump with the repo's updater, then `just check`.
- Never paste a secret: reference `${VAR:?}` (fails fast when missing), value in the sealed env file.
- No `privileged: true`, host network or `docker.sock` mount without a comment saying why.
- Publish ports on an explicit interface (`127.0.0.1:8080:80`), never bare (listens on every interface).
- A rendered or generated compose file → edit its source.
- Remove the obsolete top-level `version:` key.

## Run

```bash
just check    # the gate: config check, dclint, digest pins
```
