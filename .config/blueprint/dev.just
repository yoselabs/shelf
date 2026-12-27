# rendered by `blueprint gate render` sha256=334d8bfde11a0bad: never edit
# The repo's dev session (`.config/dev.toml`, the `any-dev` package): one command per worktree runs every service of the spec on ports held by
# the session, so two worktrees never collide and a restart keeps its url. `just dev` starts it and prints the urls (a live session is only
# reported); `just dev stop` ends it, `just dev status`, `just dev restart <service>`, `just dev logs`, `just dev open` follow.
# Never start a server another way, never pass a port: any-dev hands each service its own.
[group('dev')]
[positional-arguments]
dev *args='up':
    uv run --frozen python -I -m any_dev "$@"
