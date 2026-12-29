from __future__ import annotations

import json
from typing import TYPE_CHECKING

from mcp.shared.exceptions import McpError
from pydantic import ValidationError
from starlette.responses import Response

from a2effect import AppError, UnexpectedDefect

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from starlette.requests import Request

    from verbs._arg_errors import ArgumentFault
    from verbs._jsondoc import JsonObject

PROBLEM = "application/problem+json"


class McpHttpError(AppError, abstract=True):
    pass


class InvalidArgumentError(McpHttpError):
    kind = "input"
    code = "invalid_argument"
    http_status = 400


class UnknownArgumentError(McpHttpError):
    kind = "input"
    code = "unknown_argument"
    http_status = 400


class UnknownToolError(McpHttpError):
    kind = "input"
    code = "unknown_tool"
    http_status = 404


class UnknownOperationError(McpHttpError):
    kind = "input"
    code = "unknown_operation"
    http_status = 404


class MethodNotAllowedError(McpHttpError):
    kind = "input"
    code = "method_not_allowed"
    http_status = 405


class CrossOriginError(McpHttpError):
    kind = "policy"
    code = "cross_origin"
    http_status = 403


class QueryTooLongError(McpHttpError):
    kind = "input"
    code = "query_too_long"
    http_status = 414


class ElicitationUnavailableError(McpHttpError):
    kind = "infra"
    code = "elicitation_unavailable"
    http_status = 501
    retryable = False


def problem(error: AppError, headers: Mapping[str, str] | None = None) -> Response:
    return Response(error.to_envelope().model_dump_json(), status_code=error.http_status or 500, media_type=PROBLEM, headers=headers)


def routing_failure(_: Request, exc: Exception) -> Response:
    allow = getattr(exc, "headers", None) or {}
    return problem(
        MethodNotAllowedError("the operation does not take this method") if allow else UnknownOperationError("no such operation"), allow
    )


def classify(exc: BaseException) -> AppError:
    cause: BaseException = exc
    while not isinstance(cause, AppError) and cause.__cause__ is not None:
        cause = cause.__cause__
    match cause:
        case AppError():
            return cause
        case ValidationError():
            return InvalidArgumentError("the arguments do not fit the operation", details={"errors": _errors(cause)})
        case McpError() | RuntimeError():
            return ElicitationUnavailableError(str(cause))
        case _:
            return UnexpectedDefect(type(cause).__name__)


def from_envelope(payload: Mapping[str, object], errors: Mapping[str, type[AppError]]) -> Response:
    cls = errors.get(str(payload.get("code", "")))
    status = (cls.http_status if cls is not None else None) or 500
    return Response(_dump(payload), status_code=status, media_type=PROBLEM)


def _errors(exc: ValidationError) -> list[JsonObject]:
    return [{"loc": [str(p) for p in e["loc"]], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]


def _dump(payload: Mapping[str, object]) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode()


def render_fault(fault: ArgumentFault, hint_for: Callable[[str, str], str | None] | None = None) -> AppError:
    details: JsonObject = {"tool": fault.tool, "argument": fault.argument}
    hint = hint_for(fault.tool, fault.argument) if hint_for else None
    if not fault.unknown:
        return InvalidArgumentError(fault.message, hint=hint, details=details)
    if fault.takes:
        details["takes"] = list(fault.takes)
    return UnknownArgumentError(fault.message, hint=hint or fault.hint, details=details)
