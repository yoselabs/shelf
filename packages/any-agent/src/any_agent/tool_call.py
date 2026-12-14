"""The native file operations a policy can recognize without interpreting tool input JSON."""

from any_agent._json import Json, opt_str


def tool_name(name: str) -> str:
    """Canonical native operation; extension/MCP names retain their identity."""
    lower = name.lower()
    if lower in ("multiedit", "notebookedit", "apply_patch"):
        return "edit"
    return lower if lower in ("read", "edit", "write", "grep", "glob", "find", "ls") else name


def file_paths(inputs: dict[str, Json]) -> tuple[str, ...]:
    """Only native path fields count, never replacement text or search patterns."""
    return tuple(
        dict.fromkeys(
            path for key in ("file_path", "filePath", "path", "notebook_path", "notebookPath") if (path := opt_str(inputs.get(key)))
        )
    )
