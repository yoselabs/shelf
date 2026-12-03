"""The short Markdown summary of a report: the static caveat first, then the biggest items of each section."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .model import CompositionRoot, Contract, FolderCycle, Hub, ModuleCycle, PrefixGroup, Report

_TOP = 10


def _head(report: Report) -> list[str]:
    totals = report["totals"]
    return [
        "# Structure report",
        "",
        f"> **Static, an upper bound.** {report['note']}",
        "",
        (
            f"Packages: {', '.join(report['packages'])} · schema {report['schema_version']} · {totals['modules']} modules"
            f" · {totals['import_statements']} import statements · {totals['test_files_scanned']} test files scanned (basis: static)"
        ),
        "",
        "| clot | found |",
        "|---|---|",
        *(f"| {label} | {report[key]['count']} |" for key, label in _LABELS),
        "",
    ]


_LABELS = (
    ("module_cycles", "cycles between modules"),
    ("folder_cycles", "cycles between folders (units under one parent)"),
    ("hubs", "fan-in hubs"),
    ("prefix_groups", "flat prefix groups (subpackage candidates)"),
    ("composition_roots", "composition roots"),
    ("contracts", "drafted import-linter contracts with offenders"),
)


def _names(names: list[str]) -> str:
    return ", ".join(f"`{n}`" for n in names)


def _folder_cycle(c: FolderCycle) -> str:
    return f"- `{c['parent'] or '(roots)'}`: {c['size']} units ({c['kind']}, {c['statements']} statements): {_names(c['units'])}"


def _module_cycle(c: ModuleCycle) -> str:
    return f"- {c['size']} modules ({c['kind']}): {_names(c['modules'][:6])}{' …' if c['size'] > 6 else ''}"


def _hub(h: Hub) -> str:
    return f"- `{h['unit']}`: imported by {h['fan_in']} sibling units (imports {h['fan_out']})"


def _group(g: PrefixGroup) -> str:
    verb = "move into the existing" if g["existing_package"] else "candidate"
    return f"- `{g['parent']}.{g['prefix']}_*`: {len(g['modules'])} modules → {verb} package `{g['candidate_package']}`"


def _root(r: CompositionRoot) -> str:
    reach = ", ".join(f"{n} units of `{layer}`" for layer, n in r["reaches"].items())
    return f"- `{r['module']}`: reaches {reach}; {len(r['tests'])} test files import it"


def _contract(c: Contract) -> str:
    return f"- `{c['type']}` over `{c['parent'] or '(roots)'}`: {c['count']} imports flagged"


def _bullets(title: str, lines: list[str]) -> list[str]:
    if not lines:
        return []
    return [f"## {title}", "", *lines[:_TOP], *([f"- … and {len(lines) - _TOP} more (see the JSON)"] if len(lines) > _TOP else []), ""]


def render_markdown(report: Report) -> str:
    cycles = sorted(report["folder_cycles"]["items"], key=lambda c: (-c["size"], c["parent"]))
    modules = sorted(report["module_cycles"]["items"], key=lambda c: (-c["size"], c["modules"]))
    contracts = sorted(report["contracts"]["items"], key=lambda c: (-c["count"], c["type"], c["parent"]))
    out = _head(report)
    out += _bullets("Cycles between folders", [_folder_cycle(c) for c in cycles])
    out += _bullets("Cycles between modules", [_module_cycle(c) for c in modules])
    out += _bullets("Fan-in hubs", [_hub(h) for h in report["hubs"]["items"]])
    out += _bullets("Flat prefix groups", [_group(g) for g in report["prefix_groups"]["items"]])
    out += _bullets("Composition roots", [_root(r) for r in report["composition_roots"]["items"]])
    out += _bullets("Drafted contracts", [_contract(c) for c in contracts])
    return "\n".join(out).rstrip() + "\n"
