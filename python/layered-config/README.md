# layered-config

**Stop hand-writing the flag > file > default merge and its refusals.** One pydantic v2 model is the schema; TOML text and flags come in,
a validated model plus the layer of every key goes out, and the first error comes back as a reason from an enum you own.
Pure core: no file, no environment variable, no clock is read (the env plumbing is the separate `layered_config.env`, below); `~` expands against the `home` you pass.

**Default view:** `load(text, flags, home)` returns `Loaded` (the model and `source_of(key)`) or `Refused(reason, key, detail)`.

**Opt-ins:** `by_error` (your reasons per pydantic error type), `HomePath` fields, flags, `home`.

```python
from enum import StrEnum
from pydantic import BaseModel, ConfigDict, Field
from layered_config import ConfigLayers, HomePath, Loaded, RelativePathError

class Reason(StrEnum):
    TOML = "toml"; UNKNOWN_KEY = "unknown_key"; TYPE = "type"; RELATIVE_PATH = "relative_path"; COUNT = "count"

class Machine(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)   # an unknown key is refused
    db: HomePath = Path("/var/f.db")                          # "~/x" against the given home; relative refused
    slot_count: int = Field(default=1, ge=1, strict=True)

layers = ConfigLayers(Machine, toml=Reason.TOML, default=Reason.TYPE,
                      by_error={"extra_forbidden": Reason.UNKNOWN_KEY, RelativePathError: Reason.RELATIVE_PATH,
                                "greater_than_equal": Reason.COUNT})
found = layers.load(file_text, {"slot_count": 3}, home)   # file_text None: no file; a None flag value names no flag
match found:
    case Loaded(value=cfg): found.source_of("slot_count")   # Source.FLAG | FILE | DEFAULT
    case refused: refused.reason, refused.key, refused.detail   # Reason.COUNT, "slot_count", pydantic's message
```

| rule | |
|---|---|
| precedence | flag over file over the model's default, per dotted key (`backlogs.work.label`); nested tables are flattened for provenance |
| checked | every given value, the file's too when a flag overrides it; a required field only the merged model must have |
| refusal | `Refused(reason, key, detail)` for the first error; TOML syntax is `toml` with key `""`; an error type not in `by_error` takes `default` |
| reasons | `by_error` maps pydantic's error types (`extra_forbidden`, `int_type`, a `PydanticCustomError` type) to members of your enum |
| `source_of` (layer) | a model field neither layer set is `DEFAULT`; a name that is no field raises `KeyError` |

Not in the core: reading the environment, secrets, YAML (those are `layered_config.env`), where a config lives (see app-dirs). Underneath: pydantic v2 only.

**Extends:** `load_file(path, flags, home)` reads a TOML file and the bases its `extends` key names (a path or a list, relative to the
extending file). Bases merge in order, the file last: tables merge, lists concatenate and dedupe, scalars override. A cycle, a chain over
8 files, a missing base or a bad `extends` value is refused as the `extends=` reason you pass to `ConfigLayers` (else `default`), the
detail naming the file chain. `Loaded.origin_of("a.b")` names the file that set a key (None for a flag or a default).

`source_of(key)` answers *which layer* (`Source.FLAG | FILE | DEFAULT`); `origin_of(key)` answers *which file*. Both stay.

**Env plumbing (`layered_config.env`, formerly the settings-base package):** the one module that reads the environment, over pydantic-settings.
`resolve_env_refs(value, env=None)` expands `${VAR}`, literal on a miss. `resolve_config_path(env_var, default, env=None)` returns the
override or default only if it is a file (a set override that is no file raises `ConfigOverrideError`). `SecretStrippingYamlSource(settings_cls,
exclude=, yaml_file=)` drops caller-named secret fields from YAML. `SecretsFileSource(settings_cls, path=)` reads a TOML secrets file, mode
`0600` or `SecretsFileModeError`; list it after `env_settings`. `SettingsBaseError(ValueError)` roots both errors. `import layered_config` never loads it.
