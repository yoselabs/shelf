from __future__ import annotations

import inspect
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from a2effect import AppError
from pydantic import TypeAdapter, ValidationError
from verb_cli import GroupedCli, VerbCliError

from verbs._outcome import Outcome
from verbs._registry import DeclarationError
from verbs._reply import Reply
from verbs._surface import in_shared, in_surface

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable, Mapping, Sequence

    from verb_cli import Invocation, Lenient

    from verbs._jsondoc import JsonObject
    from verbs._wire import ErrorWire

_JSON: TypeAdapter[object] = TypeAdapter(object)
USAGE_EXIT = 2


@dataclass(frozen=True, slots=True)
class CliHooks:
    call: Callable[[str, JsonObject], object] | None = None
    render: Callable[[str, object], str | None] | None = None
    exit_for: Callable[[str, object], int] | None = None
    render_error: Callable[[Exception], str | None] | None = None
    exit_codes: Mapping[str, int] | None = None
    defect_exit: int = 1


class Cli(GroupedCli):
    def __init__(
        self,
        verbs: Mapping[str, tuple[str | None, Callable[..., object]]],
        *,
        shared: type | None = None,
        descriptions: Mapping[str, str] | None = None,
        commands: Mapping[str, Callable[..., object]] | None = None,
        command_docs: Mapping[str, str] | None = None,
        hooks: CliHooks | None = None,
        lenient: Lenient | None = None,
        names: Mapping[int, str] | None = None,
        shortcuts: Mapping[str, tuple[str, str]] | None = None,
        description: str | None = None,
        epilog: str | None = None,
        wire: ErrorWire | None = None,
    ) -> None:
        clash = sorted(set(verbs) & set(commands or {}))
        if clash:
            msg = f"a command is named like a verb: {', '.join(clash)}"
            raise DeclarationError(msg)
        merged = {**verbs, **{name: (None, fn) for name, fn in (commands or {}).items()}}
        docs = {name: inspect.getdoc(fn) or "" for name, (_, fn) in merged.items()}
        if command_docs is not None:
            if wrong := sorted(set(command_docs) ^ set(commands or {})):
                msg = f"command_docs names the commands, each once; wrong: {', '.join(wrong)}"
                raise DeclarationError(msg)
            docs.update(command_docs)
        super().__init__(merged, shared=shared, descriptions=descriptions, docs=docs)
        self.hooks = hooks or CliHooks()
        self.lenient = lenient
        self._names = dict(names or {})
        self._shortcuts = dict(shortcuts or {})
        self._description = description
        self._epilog = epilog
        self._wire = wire

    @override
    def parse(self, argv: Sequence[str] | None = None, *, prog: str | None = None, lenient: Lenient | None = None) -> Invocation:
        words = self._hoisted(list(sys.argv[1:] if argv is None else argv))
        if words and words[0] in self._shortcuts and words[0] not in self.groups and words[0] not in self.flat.verbs:
            words = [*self._shortcuts[words[0]], *words[1:]]
        elif len(words) > 1 and words[0] in self.groups and words[1] not in self.groups[words[0]].verbs and words[1] in self._shortcuts:
            words = [*self._shortcuts[words[1]], *words[2:]]
        return super().parse(words, prog=prog, lenient=lenient)

    @override
    def parser(self, *, prog: str | None = None, description: str | None = None, epilog: str | None = None) -> argparse.ArgumentParser:
        return super().parser(prog=prog, description=description or self._description, epilog=epilog or self._epilog)

    def _error_wire(self) -> ErrorWire:
        if self._wire is None:
            from a2effect import UnexpectedDefect  # noqa: PLC0415

            from verbs._wire import ErrorWire  # noqa: PLC0415

            self._wire = ErrorWire(UnexpectedDefect)
        return self._wire

    def _fail(self, exc: Exception) -> int:
        text = self.hooks.render_error(exc) if self.hooks.render_error is not None else None
        if text is None:
            text = self._error_wire().result(exc).content[0].text  # type: ignore[union-attr]
        sys.stderr.write(f"{text}\n")
        kind = getattr(exc, "kind", None)
        if kind is None or kind == "bug" or not hasattr(exc, "to_envelope_dict"):
            return self.hooks.defect_exit
        mapped = (self.hooks.exit_codes or {}).get(kind)
        return mapped if mapped is not None else (getattr(exc, "cli_exit_code", None) or 1)

    def resolve(self, argv: Sequence[str] | None = None, *, prog: str | None = None) -> tuple[str, dict[str, object]]:
        call = self.parse(argv, prog=prog, lenient=self.lenient)
        name = self._names.get(id(call.fn), call.name)
        return name, dict(inspect.signature(call.fn).bind(*call.args, **call.kwargs).arguments)

    async def run(self, argv: Sequence[str] | None = None, *, prog: str | None = None) -> int:
        from verbs._app import UNBOUND, UnboundVerbError  # noqa: PLC0415

        try:
            call = self.parse(argv, prog=prog, lenient=self.lenient)
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else USAGE_EXIT
        except ValidationError as exc:
            sys.stderr.write("\n".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()) + "\n")
            return USAGE_EXIT
        except VerbCliError as exc:
            sys.stderr.write(f"{exc}\n")
            return USAGE_EXIT
        except AppError as exc:
            return self._fail(exc)
        if getattr(call.fn, UNBOUND, False) and self.hooks.call is None:
            msg = f"{call.name}: this CLI was built from a class, so it has nothing to run on; give CliHooks.call"
            raise UnboundVerbError(msg)
        name = self._names.get(id(call.fn), call.name)
        hooks = self.hooks
        with in_shared(call.shared):
            return await self._run_call(call, name, hooks)

    async def _run_call(self, call: Invocation, name: str, hooks: CliHooks) -> int:
        try:
            with in_surface("cli"):
                value = (
                    hooks.call(name, dict(inspect.signature(call.fn).bind(*call.args, **call.kwargs).arguments))
                    if hooks.call
                    else call.call()
                )
                if inspect.isawaitable(value):
                    value = await value
        except Exception as exc:  # noqa: BLE001
            return self._fail(exc)
        reply = value if isinstance(value, Reply) else Reply(value)
        text = hooks.render(name, reply.value) if hooks.render is not None else None
        outcome = reply.value if isinstance(reply.value, Outcome) else None
        if text is None:
            text = outcome.output if outcome else reply.value if isinstance(reply.value, str) else _JSON.dump_json(reply.value).decode()
        if text or outcome is None:
            sys.stdout.write(text + "\n")
        if reply.exit_code is not None:
            return reply.exit_code
        if outcome is not None:
            return outcome.exit_code
        return hooks.exit_for(name, reply.value) if hooks.exit_for is not None else 0
