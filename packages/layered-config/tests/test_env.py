"""layered_config.env — package-level unit tests.

Covers ${VAR} interpolation, optional-config-path resolution, and the
secret-stripping YAML source.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from pydantic_settings import BaseSettings, SettingsConfigDict

from layered_config.env import (
    ConfigOverrideError,
    SecretsFileModeError,
    SecretsFileSource,
    SecretStrippingYamlSource,
    resolve_config_path,
    resolve_env_refs,
)

if TYPE_CHECKING:
    from pathlib import Path


# ── resolve_env_refs ──────────────────────────────────────────────────────────


def test_env_ref_hit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SB_HOST", "db.internal")
    assert resolve_env_refs("host=${SB_HOST}") == "host=db.internal"


def test_env_ref_miss_leaves_literal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SB_MISSING", raising=False)
    assert resolve_env_refs("host=${SB_MISSING}") == "host=${SB_MISSING}"


def test_env_ref_multiple(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SB_A", "1")
    monkeypatch.setenv("SB_B", "2")
    monkeypatch.delenv("SB_C", raising=False)
    assert resolve_env_refs("${SB_A}-${SB_B}-${SB_C}") == "1-2-${SB_C}"


def test_env_ref_no_refs_passthrough() -> None:
    assert resolve_env_refs("plain string, no refs") == "plain string, no refs"


# ── resolve_config_path ───────────────────────────────────────────────────────


def test_config_path_env_set_and_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = tmp_path / "override.yaml"
    cfg.write_text("k: v", encoding="utf-8")
    monkeypatch.setenv("SB_CONFIG", str(cfg))
    default = tmp_path / "default.yaml"  # not created
    assert resolve_config_path("SB_CONFIG", default) == cfg


def test_config_path_env_set_but_missing_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    missing = tmp_path / "does-not-exist.yaml"
    monkeypatch.setenv("SB_CONFIG", str(missing))
    default = tmp_path / "default.yaml"
    default.write_text("k: v", encoding="utf-8")
    # A typo in the override must not turn the config off (nor fall back to the default): it is an error.
    with pytest.raises(ConfigOverrideError, match="SB_CONFIG") as caught:
        resolve_config_path("SB_CONFIG", default)
    assert str(missing) in str(caught.value)


def test_config_path_env_points_at_a_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigOverrideError):
        resolve_config_path("SB_CONFIG", tmp_path / "default.yaml", env={"SB_CONFIG": str(tmp_path)})


def test_config_path_takes_the_environment_as_an_argument(tmp_path: Path) -> None:
    cfg = tmp_path / "c.yaml"
    cfg.write_text("k: v", encoding="utf-8")
    assert resolve_config_path("SB_CONFIG", tmp_path / "d.yaml", env={"SB_CONFIG": str(cfg)}) == cfg
    assert resolve_config_path("SB_CONFIG", tmp_path / "d.yaml", env={}) is None


def test_env_ref_takes_the_environment_as_an_argument() -> None:
    assert resolve_env_refs("a=${SB_X}", env={"SB_X": "1"}) == "a=1"


def test_config_path_override_error_is_a_value_error() -> None:
    assert issubclass(ConfigOverrideError, ValueError)


def test_config_path_env_unset_default_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SB_CONFIG", raising=False)
    default = tmp_path / "default.yaml"
    default.write_text("k: v", encoding="utf-8")
    assert resolve_config_path("SB_CONFIG", default) == default


def test_config_path_env_unset_default_missing_returns_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SB_CONFIG", raising=False)
    assert resolve_config_path("SB_CONFIG", tmp_path / "default.yaml") is None


# ── SecretStrippingYamlSource ─────────────────────────────────────────────────


class _Throwaway(BaseSettings):
    secret: str = ""
    kept: str = ""


def test_secret_stripping_source_drops_only_secrets(tmp_path: Path) -> None:
    cfg = tmp_path / "config.yaml"
    cfg.write_text("secret: from-yaml\nkept: also-from-yaml\n", encoding="utf-8")
    source = SecretStrippingYamlSource(_Throwaway, exclude={"secret"}, yaml_file=cfg)
    data = source()
    assert "secret" not in data
    assert data["kept"] == "also-from-yaml"


def test_secret_stripping_source_accepts_list_exclude(tmp_path: Path) -> None:
    cfg = tmp_path / "config.yaml"
    cfg.write_text("secret: x\nkept: y\n", encoding="utf-8")
    # exclude is a plain Collection, not necessarily a frozenset.
    source = SecretStrippingYamlSource(_Throwaway, exclude=["secret", "absent"], yaml_file=cfg)
    data = source()
    assert "secret" not in data
    assert data["kept"] == "y"


# ── SecretsFileSource ─────────────────────────────────────────────────────────


class _Job(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SBJ_")

    key_id: str = ""
    secret: str = ""

    @classmethod
    def settings_customise_sources(  # type: ignore[no-untyped-def]
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        return (init_settings, env_settings, SecretsFileSource(settings_cls, path=_SECRETS_PATH[0]))


_SECRETS_PATH: list[Path] = []


def _secrets(tmp_path: Path, body: str, mode: int) -> Path:
    path = tmp_path / "job.secrets.toml"
    path.write_text(body, encoding="utf-8")
    path.chmod(mode)
    _SECRETS_PATH[:] = [path]
    return path


def test_secrets_file_fills_the_fields_it_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SBJ_SECRET", raising=False)
    _secrets(tmp_path, 'secret = "from-file"\nkey_id = "k1"\n', 0o600)
    job = _Job()
    assert (job.secret, job.key_id) == ("from-file", "k1")


def test_environment_beats_the_secrets_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SBJ_SECRET", "from-env")
    _secrets(tmp_path, 'secret = "from-file"\n', 0o600)
    assert _Job().secret == "from-env"


def test_a_missing_secrets_file_is_fine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SBJ_SECRET", raising=False)
    _SECRETS_PATH[:] = [tmp_path / "absent.toml"]
    assert _Job().secret == ""


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o666])
def test_a_secrets_file_open_to_group_or_others_is_refused(tmp_path: Path, mode: int) -> None:
    path = _secrets(tmp_path, 'secret = "x"\n', mode)
    with pytest.raises(SecretsFileModeError, match=str(path)):
        _Job()


def test_the_mode_error_is_a_value_error() -> None:
    assert issubclass(SecretsFileModeError, ValueError)
