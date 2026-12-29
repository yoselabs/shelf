import importlib
import pkgutil

import pytest
from a2effect.errors import AuthError, InfrastructureError, InputError, PolicyError

import a2effect
from a2effect import AppError, register_error_kind

KIND_DEFAULTS = {"input": 400, "auth": 401, "policy": 403, "infra": 503, "bug": 500}


def _shelf_error_classes() -> list[type[AppError]]:
    for mod in pkgutil.walk_packages(a2effect.__path__, "a2effect."):
        if ".testing" not in mod.name and "_stubs" not in mod.name and "_lint" not in mod.name:
            importlib.import_module(mod.name)
    found: set[type[AppError]] = set()
    stack = list(AppError.__subclasses__())
    while stack:
        cls = stack.pop()
        stack.extend(cls.__subclasses__())
        if cls.__module__.startswith("a2effect") and ".tests." not in cls.__module__:
            found.add(cls)
    return sorted(found, key=lambda c: c.__qualname__)


SHELF_CLASSES = _shelf_error_classes()


def test_the_enumeration_finds_the_classes_the_package_ships() -> None:
    names = {c.__name__ for c in SHELF_CLASSES}
    assert {"InputError", "AuthError", "PolicyError", "InfrastructureError", "UnexpectedDefect", "InvalidInputError"} <= names


@pytest.mark.parametrize("cls", SHELF_CLASSES, ids=lambda c: c.__name__)
def test_every_shelf_error_class_has_the_status_of_its_kind(cls: type[AppError]) -> None:
    assert cls.http_status == KIND_DEFAULTS[cls.kind]


def test_a_class_declaring_no_status_gets_its_kind_default() -> None:
    for kind, status in KIND_DEFAULTS.items():
        err = type(f"{kind.title()}DefaultError", (AppError,), {"kind": kind, "code": f"{kind}_default"})
        assert getattr(err, "http_status") == status  # noqa: B009


def test_a_policy_class_can_declare_409_and_an_input_class_404() -> None:
    class VersionConflictError(AppError):
        kind = "policy"
        code = "version_conflict"
        http_status = 409

    class NotFoundError(AppError):
        kind = "input"
        code = "not_found"
        http_status = 404

    assert VersionConflictError("x").http_status == 409
    assert NotFoundError("x").http_status == 404


def test_a_subclass_inherits_its_parents_status() -> None:
    class ConflictError(PolicyError):
        kind = "policy"
        code = "conflict_parent"
        http_status = 409

    class SubConflictError(ConflictError):
        kind = "policy"
        code = "conflict_child"

    assert SubConflictError.http_status == 409


def test_a_subclass_that_changes_kind_takes_the_new_kind_default() -> None:
    class MovedError(InputError):
        kind = "infra"
        code = "moved_kind"

    assert MovedError.http_status == 503


def test_an_extension_kind_takes_its_base_kinds_status() -> None:
    register_error_kind("rate_limit_status", base="infra")
    err = type("RateLimitedError", (AppError,), {"kind": "rate_limit_status", "code": "rate_limited"})
    assert getattr(err, "http_status") == 503  # noqa: B009


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(399, id="rest-180-2"),
        pytest.param(600, id="rest-180-3"),
        pytest.param("404", id="rest-180-4"),
        pytest.param(True, id="rest-180-5"),
    ],
)
def test_a_status_outside_4xx_5xx_is_rejected_at_definition(bad: object) -> None:
    with pytest.raises(TypeError, match="http_status"):
        type("BadStatusError", (AppError,), {"kind": "input", "code": "bad_status", "http_status": bad})


def test_the_kind_bases_stay_abstract_and_carry_their_defaults() -> None:
    assert [c.http_status for c in (InputError, AuthError, PolicyError, InfrastructureError)] == [400, 401, 403, 503]
