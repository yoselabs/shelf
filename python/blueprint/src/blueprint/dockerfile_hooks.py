from __future__ import annotations

import json
import re

_IGNORE = r"\.dockerignore$"
_EXCLUDE = re.compile(r"^([ \t]*)exclude:[ \t]*(\"(?:\\.|[^\"\\])*\"|'(?:''|[^'])*'|[^\n]*?)([ \t]+#.*)?[ \t]*$", re.MULTILINE)


def _exclude_value(raw: str) -> str:
    if raw.startswith('"'):
        return str(json.loads(raw))
    return raw[1:-1].replace("''", "'") if raw.startswith("'") else raw


def _block_exclude(text: str, found: re.Match[str]) -> tuple[str, int]:
    body = []
    end = found.end() + 1
    for line in text[end:].splitlines(keepends=True):
        if line.strip() and len(line) - len(line.lstrip()) <= len(found[1]):
            break
        body.append(line)
        end += len(line)
    width = min((len(line) - len(line.lstrip()) for line in body if line.strip()), default=0)
    lines = [line[width:].rstrip("\n") for line in body]
    return (" " if found[2].startswith(">") else "\n").join(lines), end


def exclude_ignores(text: str) -> str:
    found = _EXCLUDE.search(text)
    if found is None:
        first = re.search(r"^([ \t]*)-[ \t]*id:[^\n]*", text, re.MULTILINE)
        if first is None:
            message = "Dockerfile hook has no id line"
            raise ValueError(message)
        return text[: first.end()] + f"\n{first[1]}  exclude: {_IGNORE}" + text[first.end() :]
    value = _exclude_value(found[2])
    end = found.end(2)
    suffix = ""
    if value.startswith(("|", ">")):
        value, end = _block_exclude(text, found)
        suffix = (found[3] or "") + "\n"
    if all(
        re.search(value, name)
        for name in ("Dockerfile.dockerignore", "backend/Dockerfile.server.dockerignore", "x.Dockerfile.dockerignore")
    ):
        return text
    flags = re.match(r"\(\?[aiLmsux]+\)", value)
    prefix = flags[0] if flags else ""
    close = "\n" if "x" in prefix else ""
    replacement = json.dumps(prefix + _IGNORE + "|(?:" + value[len(prefix) :] + close + ")")
    return text[: found.start(2)] + replacement + suffix + text[end:]
