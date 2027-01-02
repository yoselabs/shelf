from __future__ import annotations

import multiprocessing
from typing import TYPE_CHECKING

from blueprint.engine.ownership import Part, owned, owner, owner_from, parts_from
from blueprint.stacks.node.discovery import PROJECT_FILE
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from collections.abc import Callable

    from blueprint.project_roots import Workspace

_PROCESS_LIMIT = 0.1


def _ownership_property_workspaces(_folder: str, _read: Callable[[str], str | None]) -> dict[str, Workspace]:
    return {}


@settings(derandomize=True, max_examples=24, deadline=None)
@given(st.lists(st.sampled_from(("a", "b", "nested", "src")), min_size=1, max_size=8))
def test_ownership_preserves_deepest_owner_and_partitions_discovered_parts(segments: list[str]) -> None:
    def verify() -> None:
        folders = (".", *("/".join(segments[:depth]) for depth in range(1, len(segments) + 1)))
        found = tuple(Part(folder, "node", "") for folder in folders)
        path = f"{folders[-1]}/file.ts"
        indexed = {part.folder: part for part in found}
        assert owner(path, found) == found[-1]
        assert owner_from(path, indexed.get) == found[-1]
        assert owned(found[-1], (path, "orphan.ts"), found) == (path,)
        assert owned(found[0], (path, "orphan.ts"), found) == ("orphan.ts",)
        files = {f"{folder}/package.json".removeprefix("./"): '{"name":"part"}' for folder in folders}
        discovered = parts_from(tuple(files), files.get, (PROJECT_FILE,), _ownership_property_workspaces)
        assert {part.folder for part in discovered} == set(folders)
        assert parts_from(tuple(reversed(files)), files.get, (PROJECT_FILE,), _ownership_property_workspaces) == discovered

    process = multiprocessing.get_context("fork").Process(target=verify)
    process.start()
    try:
        process.join(_PROCESS_LIMIT)
        assert not process.is_alive(), "ownership did not terminate within its hard process limit"
        assert process.exitcode == 0
    finally:
        if process.is_alive():
            process.kill()
            process.join()
        process.close()
