"""The folder structure of a code base: packages, their children, the flat prefix groups, and the units imports are judged between."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .thresholds import THRESHOLDS

if TYPE_CHECKING:
    from collections.abc import Iterable


def _join(parent: str, name: str) -> str:
    return f"{parent}.{name}" if parent else name


class Layout:
    """Which modules are packages, which flat modules form a prefix group, and which unit a module belongs to under a parent.

    A *unit* under a parent package is one direct child of it (a module, or a whole subpackage); the flat modules of a prefix group
    are one unit, labelled `parent.prefix_*`. The parent `""` stands for the set of root packages when there are several.
    """

    def __init__(self, modules: Iterable[str]) -> None:
        self.modules = frozenset(modules)
        self.packages = frozenset(m.rpartition(".")[0] for m in self.modules if "." in m) & self.modules
        kids: dict[str, list[str]] = {}
        for module in sorted(self.modules):
            kids.setdefault(module.rpartition(".")[0], []).append(module)
        self.kids = kids
        self.group_members: dict[str, list[str]] = {}
        self.group_of: dict[str, str] = {}
        minimum = THRESHOLDS["prefix_group_min_modules"]
        for parent, children in sorted(kids.items()):
            if not parent:
                continue  # separate root packages (distributions) are never one slice
            by_prefix: dict[str, list[str]] = {}
            for child in children:
                name = child.rpartition(".")[2]
                if child in self.packages or name.startswith("_") or "_" not in name:
                    continue
                by_prefix.setdefault(name.split("_")[0], []).append(child)
            # the bare prefix module (`history` beside `history_sync`) belongs to the group too
            for prefix, members in by_prefix.items():
                bare = _join(parent, prefix)
                if bare in self.modules and bare not in self.packages:
                    members.append(bare)
                if len(members) >= minimum:
                    label = _join(parent, f"{prefix}_*")
                    self.group_members[label] = sorted(members)
                    for member in members:
                        self.group_of[member] = label

    def unit_of(self, module: str, parent: str) -> str | None:
        """The unit of `parent` holding `module`, or None when the module is `parent` itself or lies outside it."""
        if parent:
            if not module.startswith(parent + "."):
                return None
            rest = module[len(parent) + 1 :]
        else:
            rest = module
        child = _join(parent, rest.split(".")[0])
        return self.group_of.get(child, child)

    def parent_and_units(self, importer: str, imported: str) -> tuple[str, str, str] | None:
        """The lowest package both modules lie under and the two units under it, or None when one is that package or both share a unit."""
        left, right = importer.split("."), imported.split(".")
        shared = 0
        while shared < min(len(left), len(right)) and left[shared] == right[shared]:
            shared += 1
        if shared == len(left) or shared == len(right):
            return None
        parent = ".".join(left[:shared])
        a, b = self.unit_of(importer, parent), self.unit_of(imported, parent)
        if a is None or b is None or a == b:
            return None
        return parent, a, b

    def layer_of(self, module: str) -> str:
        """The first folder under a root package (`a2kay.services`), or the root-level module itself (`a2kay.app`)."""
        return ".".join(module.split(".")[:2])
