"""settings-base — the generic env/YAML plumbing behind a pydantic-settings config.

**Stop re-deriving the same three chores in every app's ``settings.py``.** The
schema (which fields, which defaults, which are secret) belongs to the app; the
*mechanism* does not:

- :func:`resolve_env_refs` — expand ``${VAR}`` references inside a loaded string,
  leaving the literal in place on a miss (so a YAML value can reference an env
  secret without templating the whole file).
- :func:`resolve_config_path` — resolve an optional config file from an env
  override or a default path, returning ``None`` unless the file actually exists
  (so a zero-config run is the expected default, not an error).
- :class:`SecretStrippingYamlSource` — a pydantic-settings YAML source that drops
  caller-named secret fields from the loaded document, forcing those to come from
  the environment only.

- :class:`SecretsFileSource` — a pydantic-settings source over a TOML file of
  secrets that must be private to its owner (mode ``0600``): a file open to group
  or others is refused, a missing one is simply empty.

Domain-free: the field names, the secret set, and the path defaults are all
caller-supplied. This package knows *how* to plumb, never *what* is being
configured.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
    """Root of every error this package raises; still a ``ValueError``, so existing handlers keep working."""


class ConfigOverrideError(SettingsBaseError):
    """An environment override names a config file that is not there (a typo must not switch the config off)."""


class SecretsFileModeError(SettingsBaseError):
    """A secrets file is readable or writable by group or others (a secret must stay private to its owner)."""


def resolve_env_refs(value: str, *, env: Mapping[str, str] | None = None) -> str:
    """Replace ``${VAR}`` with ``env[VAR]`` (default ``os.environ``); leave the literal on a miss.

    Args:
        value: A string that may contain one or more ``${VAR}`` references.
        env: The environment to read; the process environment when omitted.

    Returns:
        ``value`` with every resolvable reference expanded; unresolved
        references are left verbatim.
    """

    values = os.environ if env is None else env

    def _sub(match: re.Match[str]) -> str:
        return values.get(match.group(1), match.group(0))

    return _ENV_REF_RE.sub(_sub, value)


def resolve_config_path(env_var: str, default: Path, *, env: Mapping[str, str] | None = None) -> Path | None:
    """Resolve an optional config file from an env override or a default path.

    Args:
        env_var: Name of the environment variable that, when set, overrides the
            config location (``~`` is expanded).
        default: The fallback path consulted when ``env_var`` is unset.
        env: The environment to read; the process environment when omitted.

    Returns:
        The override when it is set and an existing file; else, when it is
        unset, ``default`` if that is an existing file, else ``None``.

    Raises:
        ConfigOverrideError: ``env_var`` is set but is not an existing file. An
            override is a statement of intent: it never falls back to
            ``default`` and never quietly turns the config off.
    """
    override = (os.environ if env is None else env).get(env_var)
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            msg = f"{env_var}={override!r} is not an existing config file"
            raise ConfigOverrideError(msg)
        return path
    return default if default.is_file() else None


class SecretStrippingYamlSource(YamlConfigSettingsSource):
    """A YAML settings source that drops caller-named secret fields.

    Any field listed in ``exclude`` is removed from the loaded YAML document, so
    those values must be supplied via the environment (or another source) rather
    than committed to a config file.
    """

    def __init__(
        self,
        settings_cls: type[BaseSettings],
        *,
        exclude: frozenset[str] | Collection[str],
        yaml_file: Path | str,
    ) -> None:
        """Initialize the source.

        Args:
            settings_cls: The ``BaseSettings`` subclass being loaded.
            exclude: Field names to strip from the loaded YAML (the secrets).
            yaml_file: Path to the YAML document.
        """
        self._exclude = frozenset(exclude)
        super().__init__(settings_cls, yaml_file=yaml_file)

    def __call__(self) -> dict[str, Any]:  # Any: pydantic-settings' PydanticBaseSettingsSource.__call__ signature
        """Load the YAML document and remove every excluded (secret) field."""
        data = super().__call__()
        for key in self._exclude:
            data.pop(key, None)
        return data


class SecretsFileSource(TomlConfigSettingsSource):
    """A settings source over a TOML file of secrets, refused unless only its owner can reach it.

    Put it after the environment source in ``settings_customise_sources`` so an environment
    variable still wins; a file that does not exist contributes nothing.
    """

    def __init__(self, settings_cls: type[BaseSettings], *, path: Path | str) -> None:
        """Initialize the source.

        Args:
            settings_cls: The ``BaseSettings`` subclass being loaded.
            path: The TOML secrets file; it may be absent.

        Raises:
            SecretsFileModeError: the file exists and its mode has any group or other bit set.
        """
        file = Path(path)
        if file.is_file() and file.stat().st_mode & 0o077:
            mode = file.stat().st_mode & 0o777
            msg = f"{file} has mode {mode:04o}; a secrets file must be private to its owner (chmod 600)"
            raise SecretsFileModeError(msg)
        super().__init__(settings_cls, toml_file=file)
