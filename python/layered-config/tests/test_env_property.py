from __future__ import annotations

import string
import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic_settings import BaseSettings

from layered_config.env import SecretStrippingYamlSource, resolve_env_refs

_VAR_NAME = st.text(alphabet=string.ascii_uppercase + "_", min_size=1, max_size=8).filter(lambda s: s[0] != "_" or len(s) > 1)
_PLAIN_TEXT = st.text(alphabet=string.printable, max_size=40)


@given(name=_VAR_NAME, value=_PLAIN_TEXT)
@settings(max_examples=200)
def test_property_set_var_never_survives_literally(name: str, value: str) -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv(name, value)
        out = resolve_env_refs(f"prefix-${{{name}}}-suffix")
    assert f"${{{name}}}" not in out
    assert out == f"prefix-{value}-suffix"


@given(name=_VAR_NAME)
@settings(max_examples=200)
def test_property_unset_var_left_literal(name: str) -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv(name, raising=False)
        template = f"prefix-${{{name}}}-suffix"
        assert resolve_env_refs(template) == template


@given(text=_PLAIN_TEXT)
@settings(max_examples=200)
def test_property_no_refs_is_identity(text: str) -> None:
    from layered_config.env import _ENV_REF_RE  # noqa: PLC0415

    if not _ENV_REF_RE.search(text):
        assert resolve_env_refs(text) == text


@given(name=_VAR_NAME, inner=_VAR_NAME)
@settings(max_examples=200)
def test_property_no_recursive_expansion(name: str, inner: str) -> None:
    if name == inner:
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv(inner, "leaked")
        mp.setenv(name, f"${{{inner}}}")
        out = resolve_env_refs(f"${{{name}}}")
    assert out == f"${{{inner}}}"
    assert "leaked" not in out


_FIELD_NAME = st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=8)
_FIELD_VALUE = st.text(alphabet=string.ascii_letters + string.digits, min_size=0, max_size=20)


@given(
    fields=st.dictionaries(_FIELD_NAME, _FIELD_VALUE, min_size=1, max_size=6),
    exclude_fraction=st.floats(min_value=0.0, max_value=1.0),
)
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_property_excluded_fields_never_leak(fields: dict[str, str], exclude_fraction: float) -> None:
    keys = list(fields)
    cut = int(len(keys) * exclude_fraction)
    excluded = set(keys[:cut])
    kept = set(keys[cut:])

    class _Model(BaseSettings):
        model_config = {"extra": "allow"}

    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp) / "config.yaml"
        cfg.write_text(
            "\n".join(f'"{k}": "{v}"' for k, v in fields.items()) + "\n",
            encoding="utf-8",
        )
        source = SecretStrippingYamlSource(_Model, exclude=excluded, yaml_file=cfg)
        data = source()

    for name in excluded:
        assert name not in data, f"excluded field {name!r} leaked into the loaded settings"
    for name in kept:
        assert data.get(name) == fields[name]
