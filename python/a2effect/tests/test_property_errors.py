from __future__ import annotations

import pytest
from a2effect.errors import _CORE_KINDS, _resolve_base_kind
from hypothesis import given, settings
from hypothesis import strategies as st

from a2effect import AppError, register_error_kind

_CORE = sorted(_CORE_KINDS)
_NON_CORE_BASE = st.text(alphabet=st.characters(categories=["L"]), min_size=1, max_size=10).filter(lambda s: s not in _CORE_KINDS)
_REGISTERED_EXT_NAME = st.text(alphabet=st.characters(categories=["L", "N"]), min_size=1, max_size=12).map(lambda s: f"pbt_reg_{s}")
_UNREGISTERED_EXT_NAME = st.text(alphabet=st.characters(categories=["L", "N"]), min_size=1, max_size=12).map(lambda s: f"pbt_unreg_{s}")


@given(name=st.sampled_from(_CORE))
@settings(max_examples=10)
def test_property_registering_any_core_kind_name_always_raises(name: str) -> None:
    with pytest.raises(ValueError, match="cannot redefine core kind"):
        register_error_kind(name, base="infra")


@given(bad_base=_NON_CORE_BASE)
@settings(max_examples=100)
def test_property_registering_with_a_non_core_base_always_raises(bad_base: str) -> None:
    with pytest.raises(ValueError, match="extension base must be a core kind"):
        register_error_kind("pbt_probe_target", base=bad_base)  # type: ignore[arg-type]


@given(ext_name=_REGISTERED_EXT_NAME, base=st.sampled_from(_CORE), retryable=st.booleans())
@settings(max_examples=100)
def test_property_a_valid_extension_resolves_to_its_declared_base(ext_name: str, base: str, retryable: bool) -> None:
    register_error_kind(ext_name, base=base, retryable=retryable)  # type: ignore[arg-type]
    assert _resolve_base_kind(ext_name) == base

    error_cls = type(f"Err_{ext_name}", (AppError,), {"kind": ext_name, "code": "probe"})
    err = error_cls("boom")
    assert err.base_kind == base
    assert err.retryable is retryable


@given(ext_name=_UNREGISTERED_EXT_NAME)
@settings(max_examples=50)
def test_property_unregistered_kind_always_raises_type_error(ext_name: str) -> None:
    error_cls_name = f"Err_unreg_{ext_name}"
    with pytest.raises(TypeError, match="unknown kind"):
        type(error_cls_name, (AppError,), {"kind": ext_name, "code": "probe"})
