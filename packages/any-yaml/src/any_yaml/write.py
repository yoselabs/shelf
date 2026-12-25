import io
from pathlib import Path

from atomic_io import atomic_replace_text
from ruamel.yaml import YAML
from yaml_merge import merge3, merge_into

from any_yaml.emitter import LosslessEmitter
from any_yaml.representer import LosslessRepresenter


def writer() -> YAML:
    yaml = YAML(typ="rt")
    yaml.Emitter = LosslessEmitter
    yaml.Representer = LosslessRepresenter
    yaml.width = 1000
    yaml.indent(mapping=2, sequence=2, offset=0)
    return yaml


def _text(yaml: YAML, data: object) -> str:
    out = io.StringIO()
    yaml.dump(data, out)
    return out.getvalue()


def dump(data: object) -> str:
    return _text(writer(), data)


def merge_text(existing: str, data: object) -> str:
    yaml = writer()
    if isinstance(data, dict):
        return _text(yaml, merge_into(yaml.load(existing), data))
    if isinstance(data, list):
        return _text(yaml, merge_into(yaml.load(existing), data))
    return dump(data)


def merge3_text(base: str | None, ours: str | None, theirs: str | None) -> str | None:
    yaml = writer()
    base_doc, ours_doc, theirs_doc = (None if text is None else yaml.load(text) for text in (base, ours, theirs))
    merged: object = merge3(base_doc, ours_doc, theirs_doc)
    return None if merged is None else _text(yaml, merged)


def write(path: Path, data: object) -> None:
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    text = merge_text(existing, data) if existing.strip() else dump(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_replace_text(path, text)


def replace(path: Path, data: object) -> None:
    atomic_replace_text(path, dump(data))
