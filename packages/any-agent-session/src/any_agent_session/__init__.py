"""any-agent-session: which agent session runs this process (Claude Code, Codex, CI or a person) and its title. Stdlib only."""

from any_agent_session.session import Session, current

__all__ = ["Session", "current"]
