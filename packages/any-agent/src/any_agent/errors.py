"""The root of what any-agent refuses."""


class AnyAgentError(Exception):
    """Root of what any-agent refuses; the `EntrySignal` / `ParentGone` exit signals stay apart on purpose."""
