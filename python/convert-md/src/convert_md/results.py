from __future__ import annotations

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version

from convert_md.base import ConversionResult
from convert_md.fidelity import grade


def engine_version(pkg: str) -> str:
    try:
        return _pkg_version(pkg)
    except PackageNotFoundError:
        return "unknown"


def graded(markdown: str, engine: str, source_size: int) -> ConversionResult:
    fidelity, lost, warnings = grade(markdown=markdown, source_size=source_size)
    return ConversionResult(body_markdown=markdown, engine=engine, fidelity=fidelity, lost=lost, warnings=warnings)
