"""verbs.contract: the API contract taken from the running app (a document, a real reply per call, the refusals)."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest
import verbs
from a2effect.errors import PolicyError
from fastmcp import FastMCP
from pydantic import BaseModel
from verbs.contract import ContractError, dumps, session, steady, write_samples

if TYPE_CHECKING:
    from pathlib import Path

    from starlette.types import ASGIApp

READ = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
CHANGE = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}


class Note(BaseModel):
    id: str
    at: str
    where: str


class LockedError(PolicyError):
    kind = "policy"
    code = "locked"
    http_status = 403


@pytest.fixture
async def api() -> ASGIApp:
    app = FastMCP("demo")

    def read(ref: str) -> Note:
        """Read a note."""
        return Note(id=ref, at="2026-12-09T10:11:12.345+03:00", where="/work/root/a.md")

    def save(ref: str) -> Note:
        """Save a note."""
        return Note(id=ref, at="2026-12-09T10:11:12Z", where="/work/root/b.md")

    def locked(ref: str) -> Note:
        """Always refused."""
        msg = f"{ref} is locked"
        raise LockedError(msg)

    for fn, hints in ((read, READ), (save, CHANGE), (locked, READ)):
        app.tool(fn, output_schema=None, annotations=hints)
    return await verbs.mount(app, errors={"locked": LockedError})


async def test_a_flat_read_goes_by_get_and_a_write_by_post_as_the_document_says(api: ASGIApp) -> None:
    async with session(api) as http:
        samples = await http.replies({"read": {"ref": "a"}, "save": {"ref": "b"}})
    assert samples == {
        "read": {"id": "a", "at": "2026-12-09T10:11:12.345+03:00", "where": "/work/root/a.md"},
        "save": {"id": "b", "at": "2026-12-09T10:11:12Z", "where": "/work/root/b.md"},
    }


async def test_the_document_is_a_copy_whose_version_is_zero(api: ASGIApp) -> None:
    async with session(api) as http:
        first = http.openapi()
        first["info"] = "changed"
        assert http.openapi()["info"] == {"title": "API", "version": "0"}
        assert "/v1/read" in json.dumps(http.openapi()["paths"])


async def test_a_call_the_api_refuses_stops_the_build_and_says_which(api: ASGIApp) -> None:
    async with session(api) as http:
        with pytest.raises(ContractError, match=r"locked was refused \(403\)"):
            await http.reply("locked", {"ref": "x"})


async def test_a_refusal_is_the_typed_problem_and_must_carry_the_status_named(api: ASGIApp) -> None:
    async with session(api) as http:
        problem = await http.refusal("locked", {"ref": "x"}, status=403)
        assert isinstance(problem, dict)
        assert problem["code"] == "locked"
        with pytest.raises(ContractError, match=r"answered 403, not 404"):
            await http.refusal("locked", {"ref": "x"}, status=404)
        with pytest.raises(ContractError, match=r"answered 200, not 403"):
            await http.refusal("read", {"ref": "x"}, status=403)


def test_steady_replaces_the_roots_the_timestamps_and_the_days_and_then_the_projects_own_marks() -> None:
    reply = {
        "where": "/work/root/a.md",
        "at": "2026-12-09T10:11:12.345+03:00",
        "day": "2026-12-09",
        "build": "abc123",
    }
    out = steady(reply, roots=["/work/root"], marks=[(re.compile(r'(?<=")abc\d+(?=")'), "0.0.0")])
    assert out == {"where": "/example/a.md", "at": "2026-01-15T09:30:00Z", "day": "2026-01-15", "build": "0.0.0"}


def test_two_runs_give_the_same_bytes() -> None:
    first = steady({"at": "2026-12-09T10:00:00Z"})
    second = steady({"at": "2027-01-02T03:04:05Z"})
    assert dumps(first) == dumps(second)


def test_dumps_is_sorted_indented_and_ends_in_one_newline() -> None:
    assert dumps({"b": 1, "a": "é"}) == '{\n  "a": "é",\n  "b": 1\n}\n'


def test_write_samples_replaces_the_folder(tmp_path: Path) -> None:
    (tmp_path / "samples").mkdir()
    (tmp_path / "samples" / "stale.json").write_text("{}")
    write_samples(tmp_path, {"read": {"id": "a"}})
    assert sorted(p.name for p in (tmp_path / "samples").iterdir()) == ["read.json"]
    assert json.loads((tmp_path / "samples" / "read.json").read_text()) == {"id": "a"}
