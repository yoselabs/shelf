"""`verbs.contract`: the committed contract of an app's HTTP API, taken from the running app.

A front end and the backend meet at files both commit: the OpenAPI document the app serves, and one real reply per call. The
front end's tests read the samples and its types are generated from the document; the backend's tests check the committed
files equal what the code builds. This is the mechanism, so each project writes only its own part: which calls, with which
arguments, over which throwaway data.

    async with session(api) as http:
        jobs = await http.reply("admin_list_jobs", {})
        samples = await http.replies({"admin_job_status": {"name": jobs[0]["name"]}, "graph_overview": {"limit": 50}})
        withheld = await http.refusal("entity_read", {"ref": "person/ada"}, status=403)
        document = http.openapi()          # `info.version` is "0": the running build's own is not committed
    text = steady(samples, roots=[tmp])   # two runs give the same bytes
    write_samples(directory, text)

A call is made the way a client makes it: `GET` with a query string for a flat read, `POST` with a JSON body for the rest,
chosen from the document. A call the API refuses stops the build (`ContractError`), so a stale argument table cannot produce a
committed error as if it were a reply.
"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, TypeAlias, cast

import httpx

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Iterable, Mapping
    from re import Pattern

    from starlette.types import ASGIApp

Args: TypeAlias = "Mapping[str, str | int | bool]"  # a call's arguments, as the API takes them

__all__ = ["Args", "ContractError", "Session", "dumps", "session", "steady", "write_samples"]

#: What a timestamp and a day become in a committed sample.
STAMP = "2026-01-15T09:30:00Z"
DAY = "2026-01-15"
_STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)")
_DAY = re.compile(r"\d{4}-\d\d-\d\d")


class ContractError(RuntimeError):
    """A call the contract names was refused, or answered another status than the one named."""


class Session:
    """The app over ASGI, in memory: no socket, the app's own call path."""

    def __init__(self, http: httpx.AsyncClient, spec: dict[str, object], prefix: str) -> None:
        self._http = http
        self._spec = spec
        self._prefix = prefix

    def openapi(self) -> dict[str, object]:
        """The document the API serves, as a fresh copy, with `info.version` set to `"0"`."""
        document = cast("dict[str, object]", json.loads(json.dumps(self._spec)))
        cast("dict[str, object]", document["info"])["version"] = "0"
        return document

    async def _send(self, verb: str, args: Args) -> httpx.Response:
        operation = cast("dict[str, object]", cast("dict[str, object]", self._spec["paths"])[f"{self._prefix}/{verb}"])
        url = f"{self._prefix}/{verb}"
        if "get" in operation:
            return await self._http.get(url, params=dict(args))
        return await self._http.post(url, json=dict(args))

    async def reply(self, verb: str, args: Args) -> object:
        """The reply of a call; a refused call raises `ContractError`."""
        response = await self._send(verb, args)
        if not response.is_success:
            msg = f"{verb} was refused ({response.status_code}): {response.text}"
            raise ContractError(msg)
        return response.json()

    async def replies(self, calls: Mapping[str, Args]) -> dict[str, object]:
        """`reply` for each call, keyed by the verb."""
        return {verb: await self.reply(verb, args) for verb, args in calls.items()}

    async def refusal(self, verb: str, args: Args, *, status: int) -> object:
        """The reply of a call that must be refused with `status`; any other status raises `ContractError`."""
        response = await self._send(verb, args)
        if response.status_code != status:
            msg = f"{verb} answered {response.status_code}, not {status}: {response.text}"
            raise ContractError(msg)
        return response.json()


@contextlib.asynccontextmanager
async def session(api: ASGIApp, *, prefix: str = "/v1") -> AsyncGenerator[Session]:
    """`api` (the app `App.api` builds) served in memory, for the `async with` body."""
    transport = httpx.ASGITransport(app=api)
    async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as http:
        response = await http.get("/openapi.json")
        response.raise_for_status()
        yield Session(http, cast("dict[str, object]", response.json()), prefix)


def steady(value: object, *, roots: Iterable[Path | str] = (), marks: Iterable[tuple[Pattern[str], str]] = ()) -> object:
    """`value` (JSON) with this run's own marks replaced, so two runs give the same bytes.

    Each of `roots` (a throwaway folder: both spellings of the path) becomes `/example`; every timestamp and day becomes
    `STAMP` and `DAY`; then each `(pattern, replacement)` of `marks` is applied, for what only the project knows differs
    (a build hash, a version stamp). Applied to the JSON text, so a mark inside a key or a string is replaced too."""
    text = json.dumps(value, ensure_ascii=False)
    for root in roots:
        for path in {str(root), str(Path(root).resolve())}:
            text = text.replace(path.replace("\\", "\\\\"), "/example")
    text = _STAMP.sub(STAMP, text)
    text = _DAY.sub(DAY, text)
    for pattern, replacement in marks:
        text = pattern.sub(replacement, text)
    return json.loads(text)


def dumps(value: object) -> str:
    """The committed form of a JSON value: sorted keys, two-space indent, a final newline."""
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_samples(directory: Path, samples: Mapping[str, object]) -> None:
    """`directory/samples/<call>.json` for each sample, replacing the folder."""
    folder = directory / "samples"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    for call, reply in samples.items():
        (folder / f"{call}.json").write_text(dumps(reply), encoding="utf-8")
