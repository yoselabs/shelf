from __future__ import annotations

from typing import TypeAlias

from ruamel.yaml.error import YAMLError

from any_yaml.read import load

PlainValue: TypeAlias = dict[str, "PlainValue"] | list["PlainValue"] | str | int | float | bool | None


class PlainValueError(YAMLError):
    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        super().__init__(f"{path}: {reason}")


def _key_path(path: str, key: object) -> str:
    if isinstance(key, str) and key.isidentifier():
        return f"{path}.{key}" if path else key
    return f"{path}[{key!r}]"


def _plain(value: object, path: str, ancestors: set[int]) -> PlainValue:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if not isinstance(value, (dict, list)):
        raise PlainValueError(path or "$", f"unsupported YAML value: {type(value).__name__}")
    identity = id(value)
    if identity in ancestors:
        raise PlainValueError(path or "$", "recursive alias")
    ancestors.add(identity)
    try:
        if isinstance(value, list):
            return [_plain(item, f"{path or '$'}[{index}]", ancestors) for index, item in enumerate(value)]
        result: dict[str, PlainValue] = {}
        for key, item in value.items():
            child = _key_path(path, key)
            if not isinstance(key, str):
                raise PlainValueError(child, "non-text key")
            result[key] = _plain(item, child, ancestors)
        return result
    finally:
        ancestors.remove(identity)


def load_plain(text: str) -> PlainValue:
    return _plain(load(text), "", set())
