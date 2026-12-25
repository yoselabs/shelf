"""Rendered body provenance shared by agent docs and just parts.

Legacy just parts are adopted when byte-identical to the current rendered body or an exact known former base render. All other
headerless parts, including stale ones, require reconciliation before any write. A malformed hash grants no permission to overwrite
or remove a part.
"""

from __future__ import annotations

import re
import tomllib
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import parts_folder

if TYPE_CHECKING:
    from collections.abc import Iterable

_JUST_HEADER = "# rendered by `blueprint gate render`"
LEGACY_PART = "legacy part, cannot tell an edit from an update"
_JUST_HASH = re.compile(rf"{re.escape(_JUST_HEADER)} sha256=([0-9a-f]{{16}}): never edit")


@cache
def _former_bodies() -> frozenset[str]:
    # Exact tracked renders preceding 14581e0c; the data records the producing commits, not template guesses.
    data = tomllib.loads(Path(__file__).with_name("shebang_bases.toml").read_text(encoding="utf-8"))
    return frozenset(entry["body"] for entry in data["base"])


def body_digest(body: str) -> str:
    """SHA-256 of the rendered UTF-8 body, first 16 hex characters."""
    if not isinstance(body, str):
        message = "rendered body must be a string"
        raise TypeError(message)
    return sha256(body.encode("utf-8")).hexdigest()[:16]


def just_parts(rendered: dict[str, str]) -> dict[str, str]:
    """Stamp final recipe and step-input bodies, leaving other outputs as given."""
    return {
        name: f"{_JUST_HEADER} sha256={body_digest(body)}: never edit\n{body}" if _protected_part(name) else body
        for name, body in rendered.items()
    }


def _protected_part(name: str) -> bool:
    return name.endswith((".just", ".base.toml")) or Path(name).name == parts_folder.STEP_INPUTS


def _part_recovery(name: str) -> str:
    return f"move custom recipes to the repo's own justfile, delete {name}, then rerun blueprint gate render"


def _just_refusal(repo: Path, name: str, expected: str | None) -> str | None:
    target = repo / name
    if not _protected_part(name) or not target.is_file():
        return None
    try:
        current = target.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        message = f"cannot read part {name}: {exc}"
        raise ModuleNotFoundError(message, path=name) from exc
    header, _, body = current.partition("\n")
    if current.startswith(_JUST_HEADER):
        hashed = _JUST_HASH.fullmatch(header)
        if hashed is not None and hashed[1] == body_digest(body):
            return None
        return f"edited part {name}: kept; reconcile then render; {_part_recovery(name)}"
    if expected is not None and current == expected.partition("\n")[2]:
        return None
    base_paths = {f"{parts_folder.FOLDER}/base.just", f"{parts_folder.LEGACY}/base.just"}
    if name in base_paths and expected is not None and current in _former_bodies():
        return None
    return f"{name}: {LEGACY_PART}; reconcile then render; {_part_recovery(name)}"


def part_refusals(repo: Path, rendered: dict[str, str], present: Iterable[str]) -> dict[str, str]:
    """Ambiguous active and stale recipe parts, by path; unreadable parts raise."""
    canonical = {name.casefold(): name for name in rendered}
    refused: dict[str, str] = {}
    for name in rendered:
        if (other := canonical[name.casefold()]) != name:
            reason = (
                f"rendered destination collision: {name} and {other}; module folders must have distinct names ignoring case; "
                "rename a module folder and update its [[module]] path, then rerun blueprint gate render"
            )
            refused[name] = refused[other] = reason
    for name in sorted(set(rendered) | set(present)):
        if name in refused:
            continue
        twin = name.replace(f"{parts_folder.LEGACY}/", f"{parts_folder.FOLDER}/", 1)
        expected_name = canonical.get(twin.casefold())
        if expected_name is not None and twin != expected_name:
            refused[name] = f"case-variant part {name}: conflicts with {expected_name}; reconcile then render; {_part_recovery(name)}"
        elif reason := _just_refusal(repo, name, rendered.get(twin)):
            refused[name] = reason
    return refused


def legacy_parts(repo: Path, rendered: dict[str, str], present: Iterable[str]) -> list[str]:
    """The parts with no header and no known former body: provenance unknown, so only the owner's approved plan may replace them."""
    return sorted(name for name, reason in part_refusals(repo, rendered, present).items() if LEGACY_PART in reason)


def stale_parts(rendered: dict[str, str], present: Iterable[str]) -> list[str]:
    """Stale paths excluding case variants of a rendered destination, which must never be unlinked after writing it."""
    names = {name.casefold() for name in rendered}
    return sorted(name for name in set(present) if name.casefold() not in names)


def require_parts(repo: Path, rendered: dict[str, str], present: Iterable[str]) -> None:
    """Refuse an ambiguous part before render or init makes its first write."""
    if refused := part_refusals(repo, rendered, present):
        message = (
            "cannot write rendered parts:\n"
            + "\n".join(dict.fromkeys(refused.values()))
            + "\nPut custom recipes in the repo's own justfile and custom step inputs in .config/gate-inputs.toml."
        )
        raise ModuleNotFoundError(message, path=".config/blueprint")


def part_drift(repo: Path, rendered: dict[str, str], present: Iterable[str]) -> list[str]:
    """Missing, outdated, stale and ambiguous parts, with reconciliation advice for custom recipes."""
    present = set(present)
    try:
        refused = part_refusals(repo, rendered, present)
    except ModuleNotFoundError as exc:
        return [f"  {exc}"]
    found = [f"  {reason}; put custom recipes in the repo's own justfile" for reason in refused.values()]
    for name, text in rendered.items():
        path = repo / name
        if name in refused:
            continue
        if not path.is_file():
            found.append(f"  {name}: missing")
        elif path.read_text() != text:
            found.append(f"  {name}: differs from what the blueprint renders (never hand-edit it; put the change in your own justfile)")
    found += [f"  {name}: no stack of this repo renders it" for name in stale_parts(rendered, present) if name not in refused]
    return found
