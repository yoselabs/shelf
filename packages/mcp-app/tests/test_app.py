"""An app can deliver a snapshot without a panel-to-server channel."""

from __future__ import annotations

import json

import pytest

from mcp_app import Resource, csp, guard_context, guard_payload, panel_runtime, supports, tool_result


def test_snapshot_resource_and_private_first_paint():
    resource = Resource("ui://example/panel", "Example", "<!doctype html><div id='wrapper'></div>")
    assert resource.registration()["mimeType"] == "text/html;profile=mcp-app"
    assert resource.tool_meta() == {"ui": {"resourceUri": resource.uri, "visibility": ["model", "app"]}}
    assert json.dumps(resource.read()["contents"]).startswith('[{"uri"') and "<!doctype" in json.dumps(resource.read())
    result = tool_result("Opened", "<p>private</p>", instance="one")
    assert result["content"] == [{"type": "text", "text": "Opened"}]
    assert "private" not in json.dumps(result["content"])
    assert result["_meta"] == {"mcp-app/html": "<p>private</p>", "mcp-app/instance": "one"}
    assert "ui/initialize" in panel_runtime()


@pytest.mark.parametrize("uri", ["https://example.com", "ui://", "ui:///panel"])
def test_resource_requires_ui_authority(uri):
    with pytest.raises(ValueError, match="ui://"):
        Resource(uri, "bad", "")


def test_context_budget_is_honest_about_tokenization():
    guard_context("abc", tokens=16000)
    guard_context("a" * 16000)  # UTF-8 bytes are a conservative fallback, not len/4.
    with pytest.raises(ValueError, match="16000"):
        guard_context("x", tokens=16001)
    with pytest.raises(ValueError, match="16000"):
        guard_context("é" * 8001)
    with pytest.raises(ValueError, match="nonnegative"):
        guard_context("x", tokens=-1)
    with pytest.raises(ValueError, match="bytes"):
        guard_payload("é", max_bytes=1)


def test_csp_warns_without_claiming_permission():
    with pytest.warns(UserWarning, match="loopback"):
        policy = csp(connect=["http://127.0.0.1:1234", "https://example.com"])
    assert policy["connectDomains"] == ["http://127.0.0.1:1234", "https://example.com"]
    assert csp() == {"connectDomains": [], "resourceDomains": [], "frameDomains": []}


@pytest.mark.parametrize(
    ("surface", "capability", "expected"),
    [
        ("claude-desktop-code", "first-paint-meta", True),
        ("claude-desktop-code", "tools-call", False),
        ("claude-desktop-code", "resources-read", False),
        ("claude-desktop-code", "fullscreen", None),
        ("claude-desktop-chat", "apps", None),
        ("terminal", "apps", False),
        ("unknown", "apps", None),
    ],
)
def test_measured_support_distinguishes_unknown(surface, capability, expected):
    assert supports(surface, capability) is expected
