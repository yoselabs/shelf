from __future__ import annotations


def written_nothing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, (str, list, dict)):
        return len(value) == 0
    return False


def opt_str(value: object) -> str | None:
    if written_nothing(value):
        return None
    try:
        return str(value)
    except Exception:  # noqa: BLE001
        return None


def str_seq(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(text for text in (opt_str(item) for item in value) if text is not None)
