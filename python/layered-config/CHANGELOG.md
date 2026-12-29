# Changelog

## Unreleased

- `ConfigLayers.load_file` with an `extends` key (relative paths; tables merge, lists concatenate and dedupe, scalars override; cycle and depth refused naming the file chain); `Loaded.origin_of` names the origin file (PR 500, shelf-nbmm.105).
- New module `layered_config.env`: absorbs `settings-base` (PR 523). `import layered_config` does not load it.

## 0.1.0

- `ConfigLayers(model, toml, default, by_error).load(text, flags, home)` returning `Loaded` or `Refused`; `HomePath`.
