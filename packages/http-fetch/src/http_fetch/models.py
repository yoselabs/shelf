from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class FetchVerdict(StrEnum):
    ok = "ok"
    not_found = "not_found"
    rate_limited = "rate_limited"
    connection_error = "connection_error"
    dns_error = "dns_error"
    timeout = "timeout"
    proxy_unavailable = "proxy_unavailable"
    too_large = "too_large"


@dataclass(slots=True, frozen=True)
class FetchOutcome:
    body: bytes
    content_type: str
    status_code: int
    final_url: str
    headers: dict[str, str] = field(default_factory=dict)
    verdict: FetchVerdict = FetchVerdict.ok
    conditional_hit: bool = False
