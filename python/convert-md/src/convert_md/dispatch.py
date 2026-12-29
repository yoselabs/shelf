from __future__ import annotations

import importlib.util
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from child_env import NotFound, find

from convert_md.base import ConversionEngine, ConversionError, ConversionResult
from convert_md.engines import (
    Html2TextEngine,
    MammothEngine,
    MarkitdownEngine,
    OpenpyxlEngine,
    PymupdfLlmEngine,
    TrafilaturaEngine,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_CHAINS: dict[str, list[type[ConversionEngine]]] = {
    ".pdf": [PymupdfLlmEngine],
    ".docx": [MammothEngine, MarkitdownEngine],
    ".pptx": [MarkitdownEngine],
    ".xlsx": [MarkitdownEngine, OpenpyxlEngine],
    ".html": [TrafilaturaEngine, Html2TextEngine],
    ".htm": [TrafilaturaEngine, Html2TextEngine],
    ".xls": [MarkitdownEngine, OpenpyxlEngine],
}

_LEGACY = {".doc", ".ppt", ".xls"}
_LEGACY_TARGET = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx"}


def fallback_chain_for(path: Path) -> list[type[ConversionEngine]]:
    return _CHAINS.get(path.suffix.lower(), [])


def select_engine(path: Path) -> type[ConversionEngine] | None:
    chain = fallback_chain_for(path)
    return chain[0] if chain else None


def convert(path: Path, *, env: Mapping[str, str]) -> ConversionResult:
    suffix = path.suffix.lower()
    if suffix in _LEGACY and suffix not in _CHAINS:
        return _convert_legacy(path, env)

    chain = fallback_chain_for(path)
    if not chain:
        return ConversionResult(
            body_markdown="",
            engine="none",
            fidelity="failed",
            lost=["all"],
            warnings=[f"unsupported_format:{suffix or 'none'}"],
        )

    errors: list[str] = []
    for engine_cls in chain:
        engine = engine_cls()
        try:
            return engine.convert(path)
        except ConversionError as exc:
            errors.append(str(exc))
            continue
    return ConversionResult(
        body_markdown="",
        engine=chain[-1]().name,
        fidelity="failed",
        lost=["all"],
        warnings=errors or ["conversion_failed"],
    )


def missing_engines(suffixes: Iterable[str], *, env: Mapping[str, str]) -> dict[str, list[str]]:
    problems: dict[str, list[str]] = {}
    for raw in suffixes:
        suffix = raw.lower() if raw.startswith(".") else f".{raw.lower()}"
        found: list[str] = []
        modern = _LEGACY_TARGET[suffix] if suffix in _LEGACY and suffix not in _CHAINS else suffix
        if modern != suffix and _libreoffice(env) is None:
            found.append("libreoffice not on PATH")
        chain = _CHAINS.get(modern, [])
        if not chain:
            found.append("no engine chain")
        for engine in chain:
            found.extend(f"{engine.__name__}: module {m!r} not installed" for m in getattr(engine, "modules", ()) if not _installed(m))
        if found:
            problems[suffix] = found
    return problems


def _installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _libreoffice(env: Mapping[str, str]) -> Path | None:
    for name in ("soffice", "libreoffice"):
        try:
            return find(name, env).path
        except NotFound:
            continue
    return None


def _convert_legacy(path: Path, env: Mapping[str, str]) -> ConversionResult:
    soffice = _libreoffice(env)
    if soffice is None:
        return ConversionResult(
            body_markdown="",
            engine="libreoffice@unknown",
            fidelity="failed",
            lost=["all"],
            warnings=["libreoffice_not_installed"],
        )
    target_suffix = _LEGACY_TARGET[path.suffix.lower()]
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run(
                [str(soffice), "--headless", "--convert-to", target_suffix.lstrip("."), "--outdir", tmp, str(path)],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            return ConversionResult(
                body_markdown="",
                engine="libreoffice@unknown",
                fidelity="failed",
                lost=["all"],
                warnings=[f"libreoffice_normalize_failed:{exc}"],
            )
        normalized = Path(tmp) / (path.stem + target_suffix)
        if not normalized.exists():
            return ConversionResult(
                body_markdown="",
                engine="libreoffice@unknown",
                fidelity="failed",
                lost=["all"],
                warnings=["normalize_no_output"],
            )
        return convert(normalized, env=env)


__all__ = ["convert", "fallback_chain_for", "missing_engines", "select_engine"]
