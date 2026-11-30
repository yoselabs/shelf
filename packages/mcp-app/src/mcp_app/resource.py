"""Server helpers: a ui:// resource, a tool result whose first paint rides in `_meta`, a CSP declaration, size guards."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any

MIME = "text/html;profile=mcp-app"
META_KEY = "mcp-app/html"
MAX_CONTEXT_TOKENS = 16000  # Claude Desktop rejects ui/update-model-context above this


@dataclass(frozen=True)
class Resource:
    uri: str
    name: str
    html: str

    def __post_init__(self) -> None:
        if not self.uri.startswith("ui://") or len(self.uri) <= len("ui://") or self.uri.startswith("ui:///"):
            msg = f"{self.uri!r}: a resource needs a ui://authority/path uri"
            raise ValueError(msg)

    def registration(self) -> dict[str, Any]:  # Any: JSON wire shape defined by the MCP Apps spec
        return {"uri": self.uri, "name": self.name, "mimeType": MIME}

    def tool_meta(self) -> dict[str, Any]:  # Any: JSON wire shape defined by the MCP Apps spec
        return {"ui": {"resourceUri": self.uri, "visibility": ["model", "app"]}}

    def read(self) -> dict[str, Any]:  # Any: JSON wire shape defined by the MCP Apps spec
        return {"contents": [{"uri": self.uri, "mimeType": MIME, "text": self.html}]}


def tool_result(text: str, html: str, **meta: str) -> dict[str, Any]:  # Any: JSON wire shape defined by the MCP Apps spec
    """The model sees only `content`; the panel paints `html` from `_meta`."""
    return {"content": [{"type": "text", "text": text}], "_meta": {META_KEY: html, **{f"mcp-app/{k}": v for k, v in meta.items()}}}


def guard_payload(text: str, *, max_bytes: int) -> str:
    if len(text.encode()) > max_bytes:
        msg = f"payload is over {max_bytes} bytes"
        raise ValueError(msg)
    return text


def guard_context(text: str, *, tokens: int | None = None) -> str:
    """Refuse a model-context update over the host cap. Without a token count, UTF-8 bytes stand in (never fewer than tokens)."""
    if tokens is not None:
        if tokens < 0:
            msg = "tokens must be nonnegative"
            raise ValueError(msg)
        if tokens > MAX_CONTEXT_TOKENS:
            msg = f"{tokens} tokens is over the {MAX_CONTEXT_TOKENS} cap"
            raise ValueError(msg)
    elif len(text.encode()) > MAX_CONTEXT_TOKENS:
        msg = f"over the {MAX_CONTEXT_TOKENS} cap (counted in UTF-8 bytes)"
        raise ValueError(msg)
    return text


def csp(
    connect: list[str] | None = None, resource: list[str] | None = None, frame: list[str] | None = None
) -> dict[str, Any]:  # Any: JSON wire shape defined by the MCP Apps spec
    """A resource CSP declaration. The host may drop http loopback even when it lists it back (measured), so warn."""
    out = {"connectDomains": list(connect or []), "resourceDomains": list(resource or []), "frameDomains": list(frame or [])}
    if any(d.startswith(("http://127.", "http://localhost", "ws://127.", "ws://localhost")) for v in out.values() for d in v):
        warnings.warn(
            "loopback domains are dropped by Claude Desktop's enforced CSP; reach local servers by a link in chat text", stacklevel=2
        )
    return out
