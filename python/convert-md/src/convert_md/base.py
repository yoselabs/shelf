from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

if TYPE_CHECKING:
    from pathlib import Path

Fidelity = Literal["high", "partial", "failed"]


@dataclass
class ConversionResult:
    body_markdown: str
    engine: str
    fidelity: Fidelity = "high"
    lost: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@runtime_checkable
class ConversionEngine(Protocol):
    name: str

    def convert(self, path: Path) -> ConversionResult: ...


class ConversionError(RuntimeError):
    pass


__all__ = ["ConversionEngine", "ConversionError", "ConversionResult", "Fidelity"]
