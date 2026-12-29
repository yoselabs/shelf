from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from a2effect.testing import contract_tests

from a2effect import AppError


class _NotFoundError(AppError):
    kind = "input"
    code = "not_found"


class _InvalidIdError(AppError):
    kind = "input"
    code = "invalid_id"


class _InfraError(AppError):
    kind = "infra"
    code = "infra"
    retryable = True


@dataclass
class _Tool:
    name: str
    raises: tuple[type[AppError], ...]


@dataclass
class _App:
    tools: list[_Tool]
    enrichers: list[Callable[..., AppError | None]] = field(default_factory=list)


def test_contract_tests_generates_envelope_round_trip() -> None:
    app = _App(tools=[_Tool("fetch", (_NotFoundError, _InvalidIdError))])
    tests = contract_tests(app, dead_enricher=False, surface_parity=False)
    assert "test_envelope_round_trip" in tests


def test_contract_tests_envelope_round_trip_passes_for_valid_setup() -> None:
    app = _App(tools=[_Tool("fetch", (_NotFoundError,))])
    tests = contract_tests(app, dead_enricher=False, surface_parity=False)
    tests["test_envelope_round_trip"]("fetch", _NotFoundError)


def test_contract_tests_disables_dead_enricher_category() -> None:
    app = _App(tools=[_Tool("fetch", (_NotFoundError,))])
    tests = contract_tests(app, dead_enricher=False, surface_parity=False)
    assert "test_dead_enricher" not in tests


def test_contract_tests_dead_enricher_detects_orphan() -> None:
    def orphan_enricher(exc: Exception) -> _InfraError | None:
        return None

    app = _App(
        tools=[_Tool("fetch", (_NotFoundError,))],
        enrichers=[orphan_enricher],
    )
    tests = contract_tests(app, envelope_round_trip=False, surface_parity=False)
    assert "test_dead_enricher" in tests
    with pytest.raises(AssertionError):
        tests["test_dead_enricher"]("orphan_enricher", "_InfraError")


def test_contract_tests_dead_enricher_passes_when_all_covered() -> None:
    def covered_enricher(exc: Exception) -> _NotFoundError | None:
        return None

    app = _App(
        tools=[_Tool("fetch", (_NotFoundError,))],
        enrichers=[covered_enricher],
    )
    tests = contract_tests(app, envelope_round_trip=False, surface_parity=False)
    tests["test_dead_enricher"]()


def test_contract_tests_surface_parity_skipped_when_renderer_absent() -> None:
    app = _App(tools=[_Tool("fetch", (_NotFoundError,))])
    tests = contract_tests(app, envelope_round_trip=False, dead_enricher=False)
    assert "test_surface_parity" not in tests


def test_contract_tests_surface_parity_detects_drift() -> None:
    class _AppWithRenderer:
        def __init__(self) -> None:
            self.tools = [_Tool("fetch", (_NotFoundError,))]
            self.enrichers: list[Callable[..., AppError | None]] = []

        @staticmethod
        def render_envelope_for(surface: str, exc: AppError) -> dict[str, object]:
            env = exc.to_envelope_dict()
            if surface == "http":
                env["hint"] = "WRONG"
            return env

    tests = contract_tests(_AppWithRenderer(), envelope_round_trip=False, dead_enricher=False)
    with pytest.raises(AssertionError):
        tests["test_surface_parity"]("fetch", _NotFoundError)


def test_contract_tests_surface_parity_passes_when_aligned() -> None:
    class _AppWithRenderer:
        def __init__(self) -> None:
            self.tools = [_Tool("fetch", (_NotFoundError,))]
            self.enrichers: list[Callable[..., AppError | None]] = []

        @staticmethod
        def render_envelope_for(surface: str, exc: AppError) -> dict[str, object]:
            return exc.to_envelope_dict()

    tests = contract_tests(_AppWithRenderer(), envelope_round_trip=False, dead_enricher=False)
    tests["test_surface_parity"]("fetch", _NotFoundError)
