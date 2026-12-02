"""verbs.lint: a tool registered outside `verbs` is a build failure, so no surface can hold an undeclared verb."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from verbs.lint import main, scan

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "line",
    [
        "@mcp.tool\ndef f(): ...",
        "@mcp.tool()\ndef f(): ...",
        "server.add_tool(t)",
        "FunctionTool.from_function(f)",
        "x = tool(f)",
        "app.registry.add_tool(t)",
        "server = app.registry",
    ],
)
def test_a_raw_registration_is_reported_with_its_line(tmp_path: Path, line: str) -> None:
    (tmp_path / "a.py").write_text(f"{line}\n", encoding="utf-8")
    found = scan(tmp_path)
    assert [(p.name, n) for p, n in found] == [("a.py", 1)]


def test_a_declared_verb_and_unrelated_calls_pass(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import verbs\n\n@verbs.read(open_world=False)\ndef f(): ...\n\nitems.add(1)\n", encoding="utf-8")
    assert scan(tmp_path) == []


def test_main_exits_one_on_a_finding_and_zero_when_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(tmp_path)]) == 0
    (tmp_path / "a.py").write_text("server.add_tool(t)\n", encoding="utf-8")
    assert main([str(tmp_path)]) == 1
    assert "a.py:1" in capsys.readouterr().out


def test_a_registration_marked_raw_with_a_reason_is_allowed_one_without_is_not(tmp_path: Path) -> None:
    source = "server.add_tool(a)  # verbs: raw the job spoke is not the agent MCP\nserver.add_tool(b)  # verbs: raw\nserver.add_tool(c)\n"
    (tmp_path / "a.py").write_text(source, encoding="utf-8")
    assert [n for _, n in scan(tmp_path)] == [2, 3]


def test_a_registry_access_needs_a_reason(tmp_path: Path) -> None:
    source = "app.registry.list_tools()  # verbs: raw the audit lists the registry it did not build\napp.registry.list_tools()\n"
    (tmp_path / "a.py").write_text(source, encoding="utf-8")
    assert [n for _, n in scan(tmp_path)] == [2]
