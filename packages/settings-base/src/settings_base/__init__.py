"""settings-base: a re-export of `layered_config.env`, kept for consumers that import `settings_base`.

The env/YAML plumbing (`${VAR}` expansion, config-path resolution, secret-stripping YAML source, 0600 secrets file)
now lives in `layered_config.env`; new code imports it from there. This shim holds no code of its own.
"""

from __future__ import annotations

from layered_config.env import (
    ConfigOverrideError,
    SecretsFileModeError,
    SecretsFileSource,
    SecretStrippingYamlSource,
    SettingsBaseError,
    resolve_config_path,
    resolve_env_refs,
)

__all__ = (
    "ConfigOverrideError",
    "SecretStrippingYamlSource",
    "SecretsFileModeError",
    "SecretsFileSource",
    "SettingsBaseError",
    "resolve_config_path",
    "resolve_env_refs",
)
