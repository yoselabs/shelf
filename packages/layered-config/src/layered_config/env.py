from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic_settings import TomlConfigSettingsSource, YamlConfigSettingsSource

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from pydantic_settings import BaseSettings

__all__ = (
    "ConfigOverrideError",
    "SecretStrippingYamlSource",
    "SecretsFileModeError",
    "SecretsFileSource",
    "SettingsBaseError",
    "resolve_config_path",
    "resolve_env_refs",
)

_ENV_REF_RE = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


class SettingsBaseError(ValueError):
    pass


class ConfigOverrideError(SettingsBaseError):
    pass


class SecretsFileModeError(SettingsBaseError):
    pass


def resolve_env_refs(value: str, *, env: Mapping[str, str] | None = None) -> str:

    values = os.environ if env is None else env

    def _sub(match: re.Match[str]) -> str:
        return values.get(match.group(1), match.group(0))

    return _ENV_REF_RE.sub(_sub, value)


def resolve_config_path(env_var: str, default: Path, *, env: Mapping[str, str] | None = None) -> Path | None:
    override = (os.environ if env is None else env).get(env_var)
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            msg = f"{env_var}={override!r} is not an existing config file"
            raise ConfigOverrideError(msg)
        return path
    return default if default.is_file() else None


class SecretStrippingYamlSource(YamlConfigSettingsSource):
    def __init__(
        self,
        settings_cls: type[BaseSettings],
        *,
        exclude: frozenset[str] | Collection[str],
        yaml_file: Path | str,
    ) -> None:
        self._exclude = frozenset(exclude)
        super().__init__(settings_cls, yaml_file=yaml_file)

    def __call__(self) -> dict[str, object]:
        data = super().__call__()
        for key in self._exclude:
            data.pop(key, None)
        return data


class SecretsFileSource(TomlConfigSettingsSource):
    def __init__(self, settings_cls: type[BaseSettings], *, path: Path | str) -> None:
        file = Path(path)
        if file.is_file() and file.stat().st_mode & 0o077:
            mode = file.stat().st_mode & 0o777
            msg = f"{file} has mode {mode:04o}; a secrets file must be private to its owner (chmod 600)"
            raise SecretsFileModeError(msg)
        super().__init__(settings_cls, toml_file=file)
