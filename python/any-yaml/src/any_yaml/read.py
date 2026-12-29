import functools
from types import MappingProxyType

from ruamel.yaml import YAML


def load(text: str) -> object:
    data: object = YAML(typ="safe", pure=True).load(text)
    return data


def _freeze(value: object) -> object:
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


@functools.lru_cache(maxsize=8192)
def read(text: str) -> object:
    return _freeze(load(text))


__all__ = ["load", "read"]
