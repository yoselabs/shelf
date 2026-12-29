from __future__ import annotations

from convert_md.base import ConversionEngine, ConversionError, ConversionResult, Fidelity
from convert_md.dispatch import convert, fallback_chain_for, missing_engines, select_engine
from convert_md.engines import (
    Html2TextEngine,
    MammothEngine,
    MarkitdownEngine,
    OpenpyxlEngine,
    PymupdfLlmEngine,
    TrafilaturaEngine,
)
from convert_md.fidelity import grade, grade_container
from convert_md.html import SourceKind, convert_html

__all__ = [
    "ConversionEngine",
    "ConversionError",
    "ConversionResult",
    "Fidelity",
    "Html2TextEngine",
    "MammothEngine",
    "MarkitdownEngine",
    "OpenpyxlEngine",
    "PymupdfLlmEngine",
    "SourceKind",
    "TrafilaturaEngine",
    "convert",
    "convert_html",
    "fallback_chain_for",
    "grade",
    "grade_container",
    "missing_engines",
    "select_engine",
]
