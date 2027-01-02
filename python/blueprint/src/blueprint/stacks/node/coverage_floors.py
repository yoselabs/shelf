from __future__ import annotations

import json
from typing import TYPE_CHECKING

from content_digest import digest_bytes

from blueprint import ratchet, rendered_header
from blueprint.config_at import files_under
from blueprint.record_history import History
from blueprint.stacks.node.part_scope import configured_parts, part_at
from blueprint.stacks.node.settings import resolve_settings

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

ROW = "stack.node.obligation.coverage-minimum"
COMMAND = "blueprint gate ratchet --lock"
_SCALE = 100
_MAXIMUM = 10000
_RECEIPT = ".config/coverage-floor.json"


def recorded(repo: Path) -> dict[str, int]:
    loaded = ratchet.load(repo)
    if isinstance(loaded, ratchet.Unreadable):
        raise TypeError(loaded.why)
    value = loaded.get(ROW, {})
    if not isinstance(value, dict) or any(n > _MAXIMUM for n in value.values()):
        message = f"{ratchet.RECORD}: invalid coverage floor"
        raise TypeError(message)
    return value


def problem(repo: Path) -> str:
    try:
        return _coverage_record_problem(repo)
    except (ValueError, TypeError, OSError) as error:
        return f"{ratchet.RECORD}: {error}"


def _coverage_record_problem(repo: Path) -> str:
    held = recorded(repo)
    receipt_path = repo / _RECEIPT
    if not held and not receipt_path.is_file() and not configured_parts(repo):
        return ""
    before = ratchet.read_record(History(repo).read(ratchet.RECORD))
    if isinstance(before, ratchet.Unreadable):
        return f"{ratchet.RECORD}: invalid base: {before.why}"
    base = before.get(ROW, {})
    if not isinstance(base, dict):
        return f"{ratchet.RECORD}: invalid base coverage floor"
    if any(value > base[key] for key, value in held.items() if key in base):
        return f"{ratchet.RECORD}: refused, coverage floors only rise; the base allows no increase in coverage debt"
    approved = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else None
    if isinstance(approved, dict):
        approved.pop("recorded", None)
    if held != base and approved != _stamp(held):
        return f"{ratchet.RECORD}: refused, coverage floors are written by `{COMMAND}`, never by hand"
    return ""


def thresholds(repo: Path, folder: str, minimum: Mapping[str, float]) -> dict[str, float]:
    held = recorded(repo)
    return {metric: min(value, (_MAXIMUM - held.get(f"{folder}::{metric}", 0)) / _SCALE) for metric, value in minimum.items()}


def workspace_run(repo: Path, folder: str) -> bool:
    return (
        any(part.workspace == folder and part.folder != folder for part in configured_parts(repo))
        and resolve_settings(repo, part_at(repo, folder)).has_minimum
    )


def options(repo: Path, folder: str, mode: str) -> list[str]:
    minimum = resolve_settings(repo, part_at(repo, folder)).thresholds
    if not minimum:
        return []
    effective = dict(minimum) if workspace_run(repo, folder) else thresholds(repo, folder, minimum)
    return [f"--coverage.thresholds.{metric}={0 if mode == 'measure' else value:g}" for metric, value in effective.items()]


def evidence(repo: Path, folder: str, minimum: Mapping[str, float]) -> str:
    effective = thresholds(repo, folder, minimum)
    return "; ".join(
        f"floor {metric}={effective[metric]:g} (minimum {value:g})" for metric, value in minimum.items() if effective[metric] < value
    )


def measurement_failed(repo: Path, folder: str, reason: str) -> None:
    path = repo / ".cache/blueprint/vitest" / folder / "coverage-measurement.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"inputs": _measurement_inputs(repo, folder), "reason": reason}) + "\n", encoding="utf-8")


def _measurement_inputs(repo: Path, folder: str) -> str:
    part = part_at(repo, folder)
    settings = resolve_settings(repo, part)
    suffixes = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs", ".vue", ".svelte", ".json", ".jsonc")
    files = {name for name in files_under(repo, part.workspace or folder, suffixes) if not name.startswith((".config/", ".cache/"))} | {
        config.path for config in settings.configs.values()
    }
    return digest_bytes(b"".join(name.encode() + b"\0" + (repo / name).read_bytes() + b"\0" for name in sorted(files)))


def _measurement(repo: Path, folder: str) -> dict[str, str]:
    path = repo / ".cache/blueprint/vitest" / folder / "coverage-measurement.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return data if data.get("reason") else {}


def measurement_problem(repo: Path, folder: str) -> str:
    data = _measurement(repo, folder)
    return data["reason"] if data and data.get("inputs") == _measurement_inputs(repo, folder) else ""


def values(repo: Path) -> dict[str, ratchet.Value]:
    held = recorded(repo)
    return {ROW: held} if held else {}


def notice(repo: Path, folder: str) -> str:
    path = repo / ".cache/blueprint/vitest" / folder / "suite/coverage/coverage-summary.json"
    if not path.is_file():
        return ""
    total = json.loads(path.read_text(encoding="utf-8"))["total"]
    minimum = resolve_settings(repo, part_at(repo, folder)).thresholds
    held = thresholds(repo, folder, minimum)
    raised = [metric for metric, value in held.items() if value < minimum[metric] and total[metric]["pct"] > value]
    return f"{folder}: floor can rise ({', '.join(raised)}): run `{COMMAND}`" if raised else ""


def receipt(repo: Path, *, previous: frozenset[str] = frozenset()) -> None:
    path = repo / _RECEIPT
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = _stamp(recorded(repo)) | {"recorded": sorted(known(repo) | set(recorded(repo)) | previous)}
    path.write_text(json.dumps(stamp, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def adopted(repo: Path) -> bool:
    return (repo / _RECEIPT).is_file() or bool(recorded(repo))


def inputs_changed(repo: Path, folder: str) -> bool:
    data = _measurement(repo, folder)
    return bool(data) and data.get("inputs") != _measurement_inputs(repo, folder)


def _stamp(held: dict[str, int]) -> dict[str, str]:
    return {"generated-by": COMMAND, "sha256": rendered_header.body_digest(json.dumps(held, sort_keys=True))}


def known(repo: Path) -> set[str]:
    path = repo / _RECEIPT
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return set(data.get("recorded", ())) | set(recorded(repo))
