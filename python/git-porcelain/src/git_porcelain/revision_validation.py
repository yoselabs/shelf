from __future__ import annotations


def validate_revisions(*revisions: str) -> None:
    if any(revision.startswith("-") for revision in revisions):
        msg = "revision must not start with '-'"
        raise ValueError(msg)
