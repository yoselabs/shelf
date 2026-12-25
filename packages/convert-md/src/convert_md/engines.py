from __future__ import annotations

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version
from typing import TYPE_CHECKING

from convert_md.base import ConversionError, ConversionResult
from convert_md.fidelity import grade, grade_container

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def _ver(pkg: str) -> str:
    try:
        return _pkg_version(pkg)
    except PackageNotFoundError:
        return "unknown"


def _result(markdown: str, engine: str, source_size: int) -> ConversionResult:
    fidelity, lost, warnings = grade(markdown=markdown, source_size=source_size)
    return ConversionResult(body_markdown=markdown, engine=engine, fidelity=fidelity, lost=lost, warnings=warnings)


def _result_container(markdown: str, engine: str, source_size: int) -> ConversionResult:
    fidelity, lost, warnings = grade_container(markdown=markdown, source_size=source_size)
    return ConversionResult(body_markdown=markdown, engine=engine, fidelity=fidelity, lost=lost, warnings=warnings)


class PymupdfLlmEngine:
    name = f"pymupdf4llm@{_ver('pymupdf4llm')}"
    modules: tuple[str, ...] = ("pymupdf4llm",)

    def convert(self, path: Path) -> ConversionResult:
        try:
            import pymupdf4llm  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            msg = f"pymupdf4llm unavailable: {exc}"
            raise ConversionError(msg) from exc
        try:
            markdown = pymupdf4llm.to_markdown(str(path), page_chunks=False)
        except Exception as exc:
            msg = f"pymupdf4llm failed on {path.name}: {exc}"
            raise ConversionError(msg) from exc
        if not isinstance(markdown, str):
            msg = "pymupdf4llm returned page chunks instead of Markdown"
            raise ConversionError(msg)
        return _result_container(markdown, self.name, path.stat().st_size)


class MammothEngine:
    name = f"mammoth@{_ver('mammoth')}"
    modules: tuple[str, ...] = ("mammoth",)

    def convert(self, path: Path) -> ConversionResult:
        try:
            import mammoth  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            msg = f"mammoth unavailable: {exc}"
            raise ConversionError(msg) from exc
        from convert_md.html import convert_html  # noqa: PLC0415

        try:
            with path.open("rb") as fh:
                html = mammoth.convert_to_html(fh).value
        except Exception as exc:
            msg = f"mammoth failed on {path.name}: {exc}"
            raise ConversionError(msg) from exc
        result = convert_html(html, source_kind="clean")
        if result.fidelity == "failed":
            msg = f"mammoth produced no content from {path.name}"
            raise ConversionError(msg)
        return ConversionResult(
            body_markdown=result.body_markdown,
            engine=f"{self.name}+{result.engine}",
            fidelity=result.fidelity,
            lost=result.lost,
            warnings=result.warnings,
        )


class MarkitdownEngine:
    name = f"markitdown@{_ver('markitdown')}"
    modules: tuple[str, ...] = ("markitdown",)

    def convert(self, path: Path) -> ConversionResult:
        try:
            from markitdown import MarkItDown  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            msg = f"markitdown unavailable: {exc}"
            raise ConversionError(msg) from exc
        try:
            markdown = MarkItDown().convert(str(path)).text_content
        except Exception as exc:
            msg = f"markitdown failed on {path.name}: {exc}"
            raise ConversionError(msg) from exc
        if path.suffix.lower() == ".pptx":
            notes = _pptx_notes(path)
            if notes:
                markdown = f"{markdown}\n\n## Speaker notes\n\n{notes}"
        return _result_container(markdown, self.name, path.stat().st_size)


class OpenpyxlEngine:
    name = f"openpyxl@{_ver('openpyxl')}"
    modules: tuple[str, ...] = ("openpyxl",)

    def convert(self, path: Path) -> ConversionResult:
        try:
            from openpyxl import load_workbook  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            msg = f"openpyxl unavailable: {exc}"
            raise ConversionError(msg) from exc
        try:
            wb = load_workbook(path, read_only=True, data_only=True)
            parts: list[str] = []
            for ws in wb.worksheets:
                parts.append(f"## {ws.title}\n")
                rows = list(ws.iter_rows(values_only=True))
                parts.extend(_rows_to_markdown(rows))
            markdown = "\n".join(parts)
        except Exception as exc:
            msg = f"openpyxl failed on {path.name}: {exc}"
            raise ConversionError(msg) from exc
        return _result_container(markdown, self.name, path.stat().st_size)


class TrafilaturaEngine:
    name = f"trafilatura@{_ver('trafilatura')}"
    modules: tuple[str, ...] = ("trafilatura",)

    def convert(self, path: Path) -> ConversionResult:
        try:
            import trafilatura  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            msg = f"trafilatura unavailable: {exc}"
            raise ConversionError(msg) from exc
        html = path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: input
        markdown = trafilatura.extract(html, output_format="markdown", include_tables=True)
        if not markdown:
            msg = f"trafilatura extracted nothing from {path.name}"
            raise ConversionError(msg)
        return _result(markdown, self.name, path.stat().st_size)


class Html2TextEngine:
    name = f"html2text@{_ver('html2text')}"
    modules: tuple[str, ...] = ("html2text",)

    def convert(self, path: Path) -> ConversionResult:
        try:
            import html2text  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            msg = f"html2text unavailable: {exc}"
            raise ConversionError(msg) from exc
        html = path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: input
        converter = html2text.HTML2Text()
        converter.body_width = 0
        markdown = converter.handle(html)
        return _result(markdown, self.name, path.stat().st_size)


def _pptx_notes(path: Path) -> str:
    try:
        from pptx import Presentation  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        return ""
    try:
        prs = Presentation(str(path))
    except Exception:  # noqa: BLE001
        return ""
    chunks: list[str] = []
    for i, slide in enumerate(prs.slides, start=1):
        if slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            text = frame.text.strip() if frame is not None else ""
            if text:
                chunks.append(f"**Slide {i}:** {text}")
    return "\n\n".join(chunks)


def _rows_to_markdown(rows: Sequence[tuple[object, ...]]) -> list[str]:
    if not rows:
        return [""]
    out: list[str] = []
    header = rows[0]
    out.append("| " + " | ".join(_cell(c) for c in header) + " |")
    out.append("| " + " | ".join("---" for _ in header) + " |")
    out.extend("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows[1:])
    out.append("")
    return out


def _cell(value: object) -> str:
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


__all__ = [
    "Html2TextEngine",
    "MammothEngine",
    "MarkitdownEngine",
    "OpenpyxlEngine",
    "PymupdfLlmEngine",
    "TrafilaturaEngine",
]
