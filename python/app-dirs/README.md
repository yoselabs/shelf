# app-dirs

**Stop copying the XDG lookup.** Where an app keeps its config, state and cache, decided in one place.
POSIX only; macOS uses the same XDG layout as Linux.

```python
from pathlib import Path
from app_dirs import cache_dir, config_dir, data_dir, ensure, plugin_data_dir, plugin_dir, state_dir, tool_home

config_dir("task-loop")                    # $XDG_CONFIG_HOME/task-loop, else ~/.config/task-loop
state_dir("task-loop")                     # $XDG_STATE_HOME/task-loop,  else ~/.local/state/task-loop
cache_dir("task-loop")                     # $XDG_CACHE_HOME/task-loop,  else ~/.cache/task-loop
ensure(cache_dir("task-loop"))             # the same, after mkdir -p
data_dir("opencode")                     # $XDG_DATA_HOME/opencode,   else ~/.local/share/opencode (a foreign tool's data)
tool_home("codex", "CODEX_HOME")         # $CODEX_HOME when set and non-empty, else ~/.codex
tool_home("claude")                      # ~/.claude (no variable)
plugin_dir("config", "task-loop")          # $CLAUDE_PLUGIN_DATA/config when that is set, else as config_dir
config_dir("x", env={"XDG_CONFIG_HOME": "/cfg"}, home=Path("/h"))  # no os.environ patching in tests
plugin_data_dir()                          # the CLAUDE_PLUGIN_DATA folder, or None
```

- An unset, empty or relative variable is ignored (the XDG spec), for the XDG variables and for
  `CLAUDE_PLUGIN_DATA` alike.
- `plugin_dir(kind, app)` is the separate plugin resolver: that variable names whichever plugin launched the
  process, so the XDG functions never read it and a tool that must not follow it (delegate keeps its own
  `DELEGATE_CONFIG_DIR`) never calls it. `kind` is `config`, `state`, `cache` or `data`: `<variable>/<kind>`.
- Nothing is created unless `ensure(path)` is called; the folder's permissions are the caller's to set.
- `app` is one folder name: empty, `.`, `..` or one holding `/` raises `ValueError`.

## Boundary

Imports no consumer app (`a2web`, `a2kay`) — enforced by `python/tests/test_boundary_app_dirs.py`.
