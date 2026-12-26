from any_agent._json import Json, opt_str


def tool_name(name: str) -> str:
    lower = name.lower()
    if lower in ("multiedit", "notebookedit", "apply_patch"):
        return "edit"
    return lower if lower in ("read", "edit", "write", "grep", "glob", "find", "ls") else name


def file_paths(inputs: dict[str, Json]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            path for key in ("file_path", "filePath", "path", "notebook_path", "notebookPath") if (path := opt_str(inputs.get(key)))
        )
    )
