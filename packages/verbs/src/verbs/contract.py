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

Args: TypeAlias = "Mapping[str, str | int | bool]"

__all__ = ["Args", "ContractError", "Session", "dumps", "session", "steady", "write_samples"]

STAMP = "2026-01-15T09:30:00Z"
DAY = "2026-01-15"
_STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)")
_DAY = re.compile(r"\d{4}-\d\d-\d\d")


class ContractError(RuntimeError):
    pass


class Session:
    def __init__(self, http: httpx.AsyncClient, spec: dict[str, object], prefix: str) -> None:
        self._http = http
        self._spec = spec
        self._prefix = prefix

    def openapi(self) -> dict[str, object]:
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
        response = await self._send(verb, args)
        if not response.is_success:
            msg = f"{verb} was refused ({response.status_code}): {response.text}"
            raise ContractError(msg)
        return response.json()

    async def replies(self, calls: Mapping[str, Args]) -> dict[str, object]:
        return {verb: await self.reply(verb, args) for verb, args in calls.items()}

    async def refusal(self, verb: str, args: Args, *, status: int) -> object:
        response = await self._send(verb, args)
        if response.status_code != status:
            msg = f"{verb} answered {response.status_code}, not {status}: {response.text}"
            raise ContractError(msg)
        return response.json()


@contextlib.asynccontextmanager
async def session(api: ASGIApp, *, prefix: str = "/v1") -> AsyncGenerator[Session]:
    transport = httpx.ASGITransport(app=api)
    async with httpx.AsyncClient(transport=transport, base_url="http://api.test") as http:
        response = await http.get("/openapi.json")
        response.raise_for_status()
        yield Session(http, cast("dict[str, object]", response.json()), prefix)


def steady(value: object, *, roots: Iterable[Path | str] = (), marks: Iterable[tuple[Pattern[str], str]] = ()) -> object:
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
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_samples(directory: Path, samples: Mapping[str, object]) -> None:
    folder = directory / "samples"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    for call, reply in samples.items():
        (folder / f"{call}.json").write_text(dumps(reply), encoding="utf-8")
