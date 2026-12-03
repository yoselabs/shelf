"""The two facts every detector reads: the modules of the code base and the import statements between them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Literal, TypeAlias, TypedDict, TypeVar


@dataclass(frozen=True)
class Import:
    """One import statement: `importer` imports `imported` at `line` of its file (static: lazy and TYPE_CHECKING imports count)."""

    importer: str
    imported: str
    line: int
    text: str


@dataclass(frozen=True)
class Snapshot:
    modules: frozenset[str]
    imports: tuple[Import, ...]


# The report, as the JSON it is dumped to. Each detector returns a list of one of these; `render` reads them back.
Edge = TypedDict("Edge", {"from": str, "to": str, "statements": int})


class ModuleCycle(TypedDict):
    modules: list[str]
    size: int
    kind: str
    pattern: str


class FolderCycle(TypedDict):
    parent: str
    units: list[str]
    size: int
    kind: str
    pattern: str
    statements: int
    edges: list[Edge]


class Hub(TypedDict):
    pattern: str
    parent: str
    unit: str
    fan_in: int
    fan_out: int
    importers: list[str]


class PrefixGroup(TypedDict):
    pattern: str
    parent: str
    prefix: str
    modules: list[str]
    candidate_package: str
    existing_package: bool


class CompositionRoot(TypedDict):
    pattern: str
    module: str
    layer: str
    reaches: dict[str, int]
    also_imports: dict[str, int]
    tests: list[str]


class Offender(TypedDict):
    importer: str
    imported: str
    line: int
    text: str


class IndependenceContract(TypedDict):
    type: Literal["independence"]
    parent: str
    units: list[str]
    blocked_by_flat_prefix_groups: list[str]
    count: int
    offenders: list[Offender]


class LayersContract(TypedDict):
    type: Literal["layers"]
    parent: str
    order: list[str]
    order_basis: str
    count: int
    offenders: list[Offender]


Contract: TypeAlias = IndependenceContract | LayersContract

T = TypeVar("T")


class Section(TypedDict, Generic[T]):
    basis: str
    count: int
    items: list[T]


class RootsSection(Section[CompositionRoot]):
    shared_base_layers: list[str]


class Totals(TypedDict):
    basis: str
    modules: int
    import_statements: int
    test_files_scanned: int
    test_files_unparsed: list[str]


class Report(TypedDict):
    schema_version: int
    basis: str
    note: str
    packages: list[str]
    totals: Totals
    module_cycles: Section[ModuleCycle]
    folder_cycles: Section[FolderCycle]
    hubs: Section[Hub]
    prefix_groups: Section[PrefixGroup]
    composition_roots: RootsSection
    contracts: Section[Contract]


class Antipattern(TypedDict):
    id: str
    detector: str
    threshold: dict[str, int]
    remedy: str
    seen_in: list[str]
