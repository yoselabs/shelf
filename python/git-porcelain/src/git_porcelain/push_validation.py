from __future__ import annotations

import re
from typing import TYPE_CHECKING

from git_porcelain.push_refs_results import RefLease
from git_porcelain.remote_validation import validate_remote

if TYPE_CHECKING:
    from collections.abc import Sequence

    from git_porcelain.push_refs_results import PushEdit

_FIRST_REF_CHARACTER = 33
_DELETE_CHARACTER = 127


def validate_edits(remote: str, edits: Sequence[PushEdit]) -> None:
    validate_remote(remote)
    if not remote or not edits or len({edit.ref for edit in edits}) != len(edits):
        msg = "push needs a remote and a nonempty batch of distinct refs"
        raise ValueError(msg)
    for edit in edits:
        if edit.new is None and not isinstance(edit, RefLease):
            msg = "deleting a ref requires an explicit lease"
            raise ValueError(msg)
        ref = edit.ref
        if (
            not ref.startswith("refs/")
            or ref.endswith(("/", "."))
            or any(token in ref for token in ("..", "@{"))
            or any(ord(c) < _FIRST_REF_CHARACTER or ord(c) == _DELETE_CHARACTER or c in "~^:?*[\\" for c in ref)
            or any(not part or part.startswith(".") or part.endswith(".lock") for part in ref.split("/"))
        ):
            msg = f"push needs a full valid ref name: {ref!r}"
            raise ValueError(msg)
        values = [edit.new]
        if isinstance(edit, RefLease):
            values.append(edit.expected)
        for value in values:
            if value is not None and (re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value) is None or set(value) == {"0"}):
                msg = "push values must be full nonzero object ids or None"
                raise ValueError(msg)
