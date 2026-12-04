"""Test helpers for the typed-error contract.

- ``contract_tests(app)``: a pytest-collectible test generator for the contract (below).
- ``envelope_of(x)`` / ``assert_refused(x, code)``: read the error envelope out of what a
  caller received (an MCP tool result, an HTTP body, its JSON text) and assert on its code.
- ``a2effect.testing.steps``: the Gherkin step ``the call is refused with "{code}"``
  (needs the ``testing`` extra's pytest-bdd).
- ``assert_explained(root, explanations)``: every concrete error under ``root`` has an explanation.


The contract checks operate against a minimal `App`-shaped protocol:

  - app.tools: iterable of objects exposing `.name: str` and `.raises: tuple[type[AppError], ...]`.
  - app.enrichers: iterable of callables annotated with a return type
    (`AppError | None` or subclass union).

Surface-parity checking additionally requires `app.render_envelope_for(surface, exc) -> dict`
to be available on the app; if missing, surface-parity tests are skipped, never failed.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Protocol, get_args, get_type_hints, runtime_checkable

import pytest

from a2effect.errors import AppError, codes

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping


@runtime_checkable
class _ToolLike(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def raises(self) -> tuple[type[AppError], ...]: ...


@runtime_checkable
class _AppLike(Protocol):
    # Read-only members: `contract_tests` only reads these, so covariant matching lets
    # a concrete `list[Tool]` satisfy `Iterable[_ToolLike]` (a mutable attr would not).
    @property
    def tools(self) -> Iterable[_ToolLike]: ...
    @property
    def enrichers(self) -> Iterable[Callable[..., AppError | None]]: ...


def _enricher_output_types(enricher: Callable[..., AppError | None]) -> set[type[AppError]]:
    try:
        hints = get_type_hints(enricher)
    except Exception:  # noqa: BLE001
        return set()
    rt = hints.get("return")
    if rt is None:
        return set()
    args = get_args(rt)
    candidates = [rt, *args]
    return {c for c in candidates if isinstance(c, type) and issubclass(c, AppError)}


def contract_tests(  # noqa: C901 — three independent check categories share one builder
    app: _AppLike,
    *,
    envelope_round_trip: bool = True,
    dead_enricher: bool = True,
    surface_parity: bool = True,
) -> dict[str, Callable[..., None]]:
    """Generate contract-test callables for an app; call at module scope.

    from a2effect.testing import contract_tests
    from myapp import app

    globals().update(contract_tests(app))
    """
    tools = list(app.tools)
    enrichers = list(getattr(app, "enrichers", ()))
    tests: dict[str, Callable[..., None]] = {}

    if envelope_round_trip:
        cases = [(tool.name, exc_type) for tool in tools for exc_type in tool.raises]
        if cases:

            @pytest.mark.parametrize(
                ("tool_name", "exc_type"),
                cases,
                ids=[f"{name}-{t.__name__}" for name, t in cases],
            )
            def test_envelope_round_trip(tool_name: str, exc_type: type[AppError]) -> None:
                instance = exc_type("sample")
                env = instance.to_envelope()
                assert env.code == exc_type.code, f"{tool_name}: code {env.code!r} != {exc_type.code!r}"  # noqa: S101
                assert env.retryable == exc_type.retryable  # noqa: S101

            tests["test_envelope_round_trip"] = test_envelope_round_trip

    if dead_enricher and enrichers:
        all_declared: set[type[AppError]] = {t for tool in tools for t in tool.raises}
        dead: list[tuple[Callable[..., AppError | None], type[AppError]]] = []
        for enricher in enrichers:
            outputs = _enricher_output_types(enricher)
            for out in outputs:
                if out is AppError:
                    continue
                if not any(issubclass(out, declared) or issubclass(declared, out) for declared in all_declared):
                    dead.append((enricher, out))
        if dead:
            params = [(getattr(e, "__qualname__", repr(e)), t.__name__) for e, t in dead]

            @pytest.mark.parametrize(
                ("enricher_name", "output_type"),
                params,
                ids=[f"{name}-{otype}" for name, otype in params],
            )
            def test_dead_enricher(enricher_name: str, output_type: str) -> None:
                msg = f"enricher {enricher_name} outputs {output_type} but no tool declares it in Raises(...)"
                raise AssertionError(msg)

            tests["test_dead_enricher"] = test_dead_enricher
        else:

            def test_dead_enricher() -> None:
                pass

            tests["test_dead_enricher"] = test_dead_enricher

    if surface_parity and hasattr(app, "render_envelope_for"):
        renderer: Callable[[str, AppError], dict[str, object]] = getattr(app, "render_envelope_for")  # noqa: B009 - dynamic optional protocol member
        cases = [(tool.name, exc_type) for tool in tools for exc_type in tool.raises]
        if cases:

            @pytest.mark.parametrize(
                ("tool_name", "exc_type"),
                cases,
                ids=[f"{name}-{t.__name__}" for name, t in cases],
            )
            def test_surface_parity(tool_name: str, exc_type: type[AppError]) -> None:
                instance = exc_type("sample")
                surfaces = ("mcp", "http", "cli")
                rendered = {s: renderer(s, instance) for s in surfaces}
                ref_keys = ("code", "retryable", "hint")
                ref = {k: rendered["mcp"].get(k) for k in ref_keys}
                for s in surfaces[1:]:
                    actual = {k: rendered[s].get(k) for k in ref_keys}
                    assert actual == ref, f"{tool_name} surface {s!r} drifted from mcp: {actual} != {ref}"  # noqa: S101

            tests["test_surface_parity"] = test_surface_parity

    return tests


def _body(received: object) -> dict[str, object]:
    """The JSON body a caller received: an MCP result's structured content or first text block,
    a mapping as is, or JSON text parsed."""
    if isinstance(received, dict):
        return received
    if isinstance(received, str | bytes):
        parsed: object = json.loads(received)
        if not isinstance(parsed, dict):
            msg = f"the body is not a JSON object: {received!r}"
            raise AssertionError(msg)  # noqa: TRY004 — a test helper fails as an assertion, whatever the cause
        return parsed
    structured = getattr(received, "structured_content", None) or getattr(received, "structuredContent", None)
    if isinstance(structured, dict):
        return structured
    content = getattr(received, "content", None) or []
    text = getattr(content[0], "text", None) if content else None
    if text is None:
        msg = f"no envelope in {received!r}: neither structured content nor a text block"
        raise AssertionError(msg)
    return _body(text)


def envelope_of(received: object) -> dict[str, object]:
    """The error envelope (``code``, ``message``, ``hint``, ``details``…) in what a caller received.

    ``received`` is an MCP tool result (``structured_content`` or its first text block holds
    ``{"error": …}``), an HTTP body, its JSON text, or the envelope itself. Returned as a plain
    mapping, so a test reads ``details`` without knowing the envelope version.
    """
    body = _body(received)
    error = body.get("error", body)
    if not isinstance(error, dict) or "code" not in error:
        msg = f"no error envelope with a code in {body!r}"
        raise AssertionError(msg)
    return error


def assert_refused(received: object, code: str) -> dict[str, object]:
    """Assert ``received`` carries an envelope with ``code``; return the envelope.

    ``None`` means the call succeeded, which fails with that said."""
    if received is None:
        msg = f"expected a refusal with {code!r}, the call succeeded"
        raise AssertionError(msg)
    error = envelope_of(received)
    if error["code"] != code:
        msg = f"expected a refusal with {code!r}, got {error['code']!r}: {error}"
        raise AssertionError(msg)
    return error


def assert_explained(root: type[AppError], explanations: Mapping[str, str] | None = None) -> None:
    """Fail unless every concrete error under ``root`` has an explanation, naming the ones that lack it.

    An error is explained by its own ``hint`` or an ``explanations`` entry keyed by its code (the
    text a backend adapter supplies). An entry for a code no error under ``root`` declares fails
    too, so a deleted error cannot leave stale text behind.
    """
    known = codes(root)
    given = dict(explanations or {})
    missing = sorted(code for code, cls in known.items() if not (cls.hint or "").strip() and not given.get(code, "").strip())
    stale = sorted(set(given) - set(known))
    if missing or stale:
        msg = f"unexplained error codes: {missing}; explanations for unknown codes: {stale}"
        raise AssertionError(msg)
