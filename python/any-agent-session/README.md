# any-agent-session

Which agent session runs this process, and the title a person knows it by, so a lock holder, a log line or a report can say
"Claude session "Gate locking behavior" (7e30e21f)" instead of a pid or a branch. It reads only the files the agent already
keeps (no tokens, no network), works the same on macOS, Linux and Windows, and never raises: a miss leaves the id.

```python
import getpass, os, socket
from pathlib import Path
from any_agent_session import current

who = current(os.environ, home=Path.home(), user=getpass.getuser(), host=socket.gethostname(), cwd=Path.cwd())
who.label()   # 'Claude session "Gate locking behavior" (7e30e21f)' | 'Codex thread 01a23d00' | 'CI run (denis@mac)' | 'manual run (denis@mac)'
```

| agent | known by | title from |
|---|---|---|
| Codex | `CODEX_THREAD_ID` | the last `thread_name` for the id in `$CODEX_HOME/session_index.jsonl` (default `~/.codex`); an unnamed thread (every `codex exec`) has none |
| Claude Code, desktop and CLI | `CLAUDE_CODE_SESSION_ID` | the last `custom-title` (the sidebar title; the CLI's `/rename`), else the last `ai-title`, of `$CLAUDE_CONFIG_DIR/projects/*/<id>.jsonl` (default `~/.claude`) |
| CI | `CI` set and not `0`/`false`/`no` | none |
| a person by hand | nothing above | none |

Codex is checked first: it inherits the variables of the Claude session that started it. Both file formats are the vendors' own
and undocumented; a changed format reads as "no title", and `Session.problem` says when a file could not be read.

**Default view:** `Session.label()`, one line.
**Opt-ins:** the fields `agent`, `id`, `title`, `where`, `problem`.

Not here: the desktop app's own session id (`CLAUDE_CODE_HOST_SESSION_ID`), and reading the environment: the caller passes it.
