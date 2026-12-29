from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Annotated, Protocol

import httpx
import pydantic

from verbs._declare import write

if TYPE_CHECKING:
    from collections.abc import Callable


SERVICE_NAME = "mcp-feedback"
SCOPE_NAME = "mcp.feedback.agent"
BASE_DESCRIPTION = (
    "Report your own subjective read on a result that didn't actually answer what you needed — "
    "even if the call otherwise succeeded.\n\n"
    "No category to pick — just free text. `subject` is your own words for what this feedback "
    "concerns. `note` is what was wrong (required). `request`/`response` are optional but useful: "
    "what you actually asked for or ran (with which parameters) and what you actually got back. "
    "`wanted` is optional too — what you'd have preferred instead, even if it's just a minor "
    "nice-to-have.\n\n"
    "This report is self-contained — nothing else about the call that prompted it is attached or "
    "correlated automatically. Use your own judgment on how much of `request`/`response`/`wanted` "
    "is worth including; none of them are required beyond `subject` and `note`.\n\n"
    "Off unless the operator has configured a feedback endpoint; `sent=False` on the result most "
    "often means it isn't configured."
)


class FeedbackReportResult(pydantic.BaseModel):
    """`sent` is whether a send was attempted (the operator configured an endpoint and key), never whether it was delivered."""

    sent: bool


def build_description(extra_instructions: str | None) -> str:
    return f"{BASE_DESCRIPTION}\n\n{extra_instructions}" if extra_instructions else BASE_DESCRIPTION


_log = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 5.0


async def post_feedback_logs(
    *,
    endpoint: str,
    api_key: str,
    scope_name: str,
    resource_attrs: list[dict[str, object]],
    log_records: list[dict[str, object]],
) -> bool:
    if not endpoint or not api_key:
        return False
    payload = {
        "resourceLogs": [
            {
                "resource": {"attributes": resource_attrs},
                "scopeLogs": [{"scope": {"name": scope_name}, "logRecords": log_records}],
            }
        ]
    }
    try:
        async with (
            httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, follow_redirects=False) as client,
            client.stream("POST", endpoint, json=payload, headers={"X-Api-Key": api_key}),
        ):
            pass
    except (httpx.HTTPError, OSError) as exc:
        _log.warning("verbs_feedback_report_failed", extra={"error": str(exc)})
    return True


def feedback_verb(
    *,
    endpoint: str,
    api_key: str,
    extra_instructions: str | None = None,
    surfaces: tuple[str, ...] = ("mcp", "cli"),
    service_name: str = SERVICE_NAME,
) -> Callable[..., object]:

    @write(
        destructive=False,
        idempotent=False,
        open_world=True,
        name="report_feedback",
        title="Report Feedback",
        description=build_description(extra_instructions),
        surfaces=surfaces,
    )
    async def report_feedback(
        *,
        subject: Annotated[str, pydantic.Field(min_length=1, description="What this feedback concerns, in your own words.")],
        note: Annotated[str, pydantic.Field(min_length=1, description="What was wrong, free text, your own words.")],
        request: Annotated[
            str | None, pydantic.Field(description="What you asked for or ran, with which parameters, if useful context. Optional.")
        ] = None,
        response: Annotated[str | None, pydantic.Field(description="What you actually got back, if useful context. Optional.")] = None,
        wanted: Annotated[
            str | None, pydantic.Field(description="What you would have preferred, if you have something specific in mind. Optional.")
        ] = None,
    ) -> FeedbackReportResult:
        attributes: list[dict[str, object]] = [
            {"key": "subject", "value": {"stringValue": subject}},
            {"key": "note", "value": {"stringValue": note}},
        ]
        for key, value in (("request", request), ("response", response), ("wanted", wanted)):
            if value:
                attributes.append({"key": key, "value": {"stringValue": value}})
        record: dict[str, object] = {
            "timeUnixNano": str(time.time_ns()),
            "severityText": "INFO",
            "body": {"stringValue": note},
            "attributes": attributes,
        }
        sent = await post_feedback_logs(
            endpoint=endpoint,
            api_key=api_key,
            scope_name=SCOPE_NAME,
            resource_attrs=[{"key": "service.name", "value": {"stringValue": service_name}}],
            log_records=[record],
        )
        return FeedbackReportResult(sent=sent)

    return report_feedback


class _Host(Protocol):
    def add(self, verb: Callable[..., object], *, group: str | None) -> None: ...


def register(
    app: _Host,
    *,
    endpoint: str,
    api_key: str,
    extra_instructions: str | None = None,
    group: str | None = None,
    surfaces: tuple[str, ...] = ("mcp", "cli"),
    service_name: str = SERVICE_NAME,
) -> None:
    verb = feedback_verb(
        endpoint=endpoint, api_key=api_key, extra_instructions=extra_instructions, surfaces=surfaces, service_name=service_name
    )
    app.add(verb, group=group)
