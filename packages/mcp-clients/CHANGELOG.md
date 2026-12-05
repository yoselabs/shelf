# mcp-clients — changelog

AI-facing only: one line per contract-shape change, arrow notation.

- 0.2.0: `client_statuses(server, home, *, which=shutil.which, ...)`  ⇒  `client_statuses(server, home, *, env, ...)` (`env` required): a client's program is found with `child_env.find` on `env["PATH"]`; the process PATH is never read; `install_dir` under `home` is still checked by existence
- 0.2.0: new dependency `child-env>=0.2,<1`

- 0.3.0: `KNOWN_CLIENTS` ⇒ includes Codex CLI/desktop and TOML config; disabled or non-object server entries ⇒ not connected
- 0.3.0: `McpClient` ⇒ adds `config_dir_env`; `configured_servers(client, home)` ⇒ `configured_servers(client, home, *, env=None)` to resolve the directory override
