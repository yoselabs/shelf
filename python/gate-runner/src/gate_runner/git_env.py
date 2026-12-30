from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, MutableMapping

GIT_LOCATION = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_PREFIX",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_IMPLICIT_WORK_TREE",
    }
)


def without_git_location(env: Mapping[str, str]) -> dict[str, str]:
    return {name: value for name, value in env.items() if name not in GIT_LOCATION}


def clear_git_location(env: MutableMapping[str, str]) -> None:
    for name in GIT_LOCATION:
        env.pop(name, None)
