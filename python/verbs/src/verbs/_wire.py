from __future__ import annotations

import functools
import inspect
import json
import logging
import uuid
from typing import TYPE_CHECKING, ClassVar, Protocol, runtime_checkable

from fastmcp.tools import ToolResult

from verbs._invoke import invoke
from verbs._jsondoc import obj

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from verbs._jsondoc import JsonObject

DETAILS_CHARS = 2_000

_LOG = logging.getLogger(__name__)


@runtime_checkable
class TypedError(Protocol):
    kind: ClassVar[str]

    def to_envelope_dict(self) -> JsonObject: ...


def envelope_text(envelope: Mapping[str, object], *, details_chars: int = DETAILS_CHARS) -> str:
    lines = [str(envelope["message"])]
    if envelope.get("hint"):
        lines.append(f"Hint: {envelope['hint']}")
    if envelope.get("details"):
        details = json.dumps(envelope["details"], ensure_ascii=False, default=str, separators=(",", ":"))
        if len(details) > details_chars:
            details = details[:details_chars] + "… (cut; the structured error holds all of it)"
        lines.append(f"Details: {details}")
    return "\n".join(lines)


def _envelope_only(_error: TypedError, envelope: Mapping[str, object]) -> str:
    return envelope_text(envelope)


def _fresh_trace_id(_exc: BaseException) -> str:
    return str(uuid.uuid4())


def _hidden(_exc: BaseException, trace_id: str) -> str:
    return f"internal error; trace_id={trace_id}"


class ErrorWire:
    def __init__(
        self,
        defect: Callable[[str], TypedError],
        *,
        trace_id: Callable[[BaseException], str] = _fresh_trace_id,
        text: Callable[[TypedError, Mapping[str, object]], str] = _envelope_only,
        passthrough: tuple[type[BaseException], ...] = (),
        logger: logging.Logger | None = None,
        defect_message: Callable[[BaseException, str], str] = _hidden,
    ) -> None:
        self._defect = defect
        self._defect_message = defect_message
        self._trace_id = trace_id
        self._text = text
        self._passthrough = passthrough
        self._log = logger or _LOG

    def result(self, exc: Exception) -> ToolResult:
        if isinstance(exc, TypedError) and exc.kind != "bug":
            typed: TypedError = exc
            envelope = exc.to_envelope_dict()
        else:
            trace_id = self._trace_id(exc)
            self._log.error("internal_error trace_id=%s", trace_id, exc_info=exc)
            typed = exc if isinstance(exc, TypedError) else self._defect(self._defect_message(exc, trace_id))
            envelope = typed.to_envelope_dict()
            envelope["details"] = {**obj(envelope.get("details")), "trace_id": trace_id}
        return ToolResult(content=self._text(typed, envelope), structured_content={"error": envelope}, is_error=True)

    def guard(self, fn: Callable[..., object]) -> Callable[..., object]:

        @functools.wraps(fn)
        async def _guarded(**kwargs: object) -> object:
            try:
                return await invoke(fn, kwargs)
            except self._passthrough:
                raise
            except Exception as exc:  # noqa: BLE001
                return self.result(exc)

        setattr(_guarded, "__signature__", inspect.signature(fn))  # noqa: B010
        return _guarded


__all__ = ["DETAILS_CHARS", "ErrorWire", "TypedError", "envelope_text"]
