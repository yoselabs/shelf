from __future__ import annotations

import posixpath
import re
import shlex
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, override

from blueprint.model_walk import toml_table as as_table
from blueprint.tools import floor_tsc
from blueprint.tools.typescript_config import SUFFIXES, joined, parsed

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

_IMPORT = re.compile(r"^import\??\s+['\"]([^'\"]+)['\"]", re.MULTILINE)
_MODULE = re.compile(r"^mod\??\s+([\w-]+)(?:\s+['\"]([^'\"]+)['\"])?", re.MULTILINE)
_RECIPE = re.compile(r"^([\w-]+)(?:\s+[^:=]*)?:(?!=)(.*)$")
_NOT_CHECKING = frozenset({"--noCheck", "--showConfig", "--listFilesOnly", "--help", "--version"})


def _recipe_bodies(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    current = ""
    for line in text.splitlines():
        if match := _RECIPE.match(line):
            current = match[1]
            result[current] = match[2] + "\n"
        elif line[:1].isspace() and current:
            result[current] += line.strip() + "\n"
        elif line and not line.startswith("#"):
            current = ""
    return result


def _shell_parts(line: str) -> list[list[str]]:
    lexer = shlex.shlex(line.strip().lstrip("@"), posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    try:
        words = list(lexer)
    except ValueError as exc:
        message = f"TypeScript gate command cannot be read: {line}"
        raise ValueError(message) from exc
    if "||" in words:
        return []
    parts: list[list[str]] = [[]]
    for word in words:
        if word in {"&&", ";", "||", "|"}:
            parts.append([])
        else:
            parts[-1].append(word)
    return parts


def _projects(args: list[str]) -> list[tuple[str, bool]]:
    if any(arg.partition("=")[0] in _NOT_CHECKING for arg in args):
        return []
    build = "-b" in args or "--build" in args
    if build:
        args = args[args.index("-b" if "-b" in args else "--build") + 1 :]
        return [(a, True) for a in args if not a.startswith("-")] or [("tsconfig.json", True)]
    project = next((a.split("=", 1)[1] for a in args if a.startswith("--project=")), None)
    for option in ("-p", "--project"):
        if option in args and args.index(option) + 1 < len(args):
            project = args[args.index(option) + 1]
    return [(project or "tsconfig.json", False)]


def _tsc_arguments(words: list[str]) -> list[str] | None:
    if posixpath.basename(words[0]) == "tsc":
        return words[1:]
    if words[:2] in (["pnpm", "exec"], ["yarn", "exec"], ["npx", "--no-install"]):
        return words[3:] if words[2:3] and posixpath.basename(words[2]) == "tsc" else None
    return None


def _blueprint_step(words: list[str]) -> str:
    if "gate" not in words:
        return ""
    index = words.index("gate")
    if index and posixpath.basename(words[index - 1]) == "blueprint" and len(words) > index + 1:
        return words[index + 1]
    return ""


def _propagates_failure(line: str) -> bool:
    return not (line.strip().lstrip("@").startswith("-") or any(c in line for c in (";", "|", "\\", "`", "$")))


def _just_calls(body: str, accepts: Callable[[str], bool]) -> list[str]:
    return [
        words[1]
        for line in body.splitlines()
        if re.search(r"\bjust\s", line) and accepts(line)
        for words in _shell_parts(line)
        if words[:1] == ["just"] and words[1:]
    ]


def _weakens_floor(args: list[str]) -> bool:
    options: dict[str, object] = {}
    for index, arg in enumerate(args):
        key, equals, value = arg.removeprefix("--").partition("=")
        if arg.startswith("--"):
            value = value if equals else args[index + 1] if index + 1 < len(args) else "true"
            options[key] = value != "false"
    return bool(list(floor_tsc.weaknesses({"compilerOptions": options})))


class Commands:
    def __init__(self, read: Callable[[str], str | None], *, names: Iterable[str] = ()) -> None:
        self.names = tuple(names)
        self.read = read
        self.recipes: dict[str, tuple[str, str, str]] = {}
        self.loaded: set[tuple[str, str]] = set()
        self.configs: list[tuple[str, bool, bool]] = []
        self.loose: list[str] = []
        self.files: set[str] = set()
        self.unresolved_files: set[str] = set()

    def accepts_line(self, _line: str) -> bool:
        return True

    def accepts_arguments(self, _args: list[str]) -> bool:
        return True

    def load(self, file: str, prefix: str = "", cwd: str = ".") -> None:
        if (file, prefix) in self.loaded:
            return
        self.loaded.add((file, prefix))
        text = self.read(file)
        if text is None:
            return
        folder = posixpath.dirname(file)
        for name in _IMPORT.findall(text):
            self.load(joined(folder, name), prefix, cwd)
        self.modules(folder, text, prefix)
        self.recipes.update({prefix + name: (cwd, prefix, body) for name, body in _recipe_bodies(text).items()})

    def modules(self, folder: str, text: str, prefix: str) -> None:
        for name, rel in _MODULE.findall(text):
            candidates = [rel] if rel else [name + ".just", name + "/mod.just"]
            for candidate in candidates:
                target = joined(folder, candidate)
                if self.read(target) is not None:
                    self.load(target, prefix + name + "::", posixpath.dirname(target) or ".")
                    break

    def reached(self) -> list[tuple[str, str]]:
        for file in ("justfile", "Justfile", ".justfile"):
            if self.read(file) is not None:
                self.load(file)
                break
        queue, seen, out = ["check"], set[str](), list[tuple[str, str]]()
        while queue:
            name = queue.pop()
            if name in seen or name not in self.recipes:
                continue
            seen.add(name)
            cwd, scope, body = self.recipes[name]
            dependencies, _, commands = body.partition("\n")
            calls = _just_calls(commands, self.accepts_line)
            for token in [*re.findall(r"[\w-]+(?:::[\w-]+)*", dependencies), *calls]:
                target = scope + token if scope + token in self.recipes else token
                if target in self.recipes:
                    queue.append(target)
            out.append((cwd, commands))
        return out

    def programs(self) -> None:
        for cwd, body in self.reached():
            self.command(cwd, body, frozenset())

    def command(self, cwd: str, body: str, seen: frozenset[tuple[str, str]]) -> None:
        for line in body.splitlines():
            if not re.search(r"\b(?:tsc|folder-types|js-lint|pnpm|npm|yarn)\b", line):
                continue
            if not self.accepts_line(line):
                continue
            directory = cwd
            for words in _shell_parts(line):
                if not words or words[0] in {"echo", "printf"}:
                    continue
                if words[:1] == ["cd"] and len(words[1:]) == 1:
                    directory = joined(directory, words[1])
                else:
                    self.invocation(directory, words, seen)

    def invocation(self, directory: str, words: list[str], seen: frozenset[tuple[str, str]]) -> None:
        if words[:1] == ["pnpm"] and words[1:2] and words[1].startswith("--filter"):
            self.filtered(directory, words[1:], seen)
            return
        step = _blueprint_step(words)
        if step == "folder-types":
            self.configs.append((joined(directory, "tsconfig.json"), False, True))
        elif step == "js-lint":
            self.loose.append(directory)
        elif (args := _tsc_arguments(words)) is not None:
            if not self.accepts_arguments(args):
                return
            if any(arg.partition("=")[0] in _NOT_CHECKING for arg in args):
                return
            if any(a.endswith(SUFFIXES) for a in args) and not {"-p", "--project", "-b", "--build"}.intersection(args):
                roots = self.unresolved_files if "--noResolve" in args else self.files
                roots.update(joined(directory, a) for a in args if a.endswith(SUFFIXES))
            else:
                self.configs.extend((joined(directory, p), build, "--noResolve" not in args) for p, build in _projects(args))
        elif words[0] in {"pnpm", "npm", "yarn"}:
            self.script(directory, words[1:], seen)

    def filtered(self, directory: str, args: list[str], seen: frozenset[tuple[str, str]]) -> None:
        selectors = []
        while args:
            flag = args.pop(0)
            if flag == "exec":
                break
            if flag == "--filter" and args:
                selectors.append(args.pop(0))
            elif flag.startswith("--filter="):
                selectors.append(flag.partition("=")[2])
            else:
                return
        else:
            return
        packages = self.workspace_packages(directory)
        folders = []
        for selector in selectors:
            if not re.fullmatch(r"(?:@[\w-]+/)?[\w-]+(?:[.-][\w-]+)*", selector) or len(packages.get(selector, [])) != 1:
                return
            folders.extend(packages[selector])
        for folder in folders:
            self.invocation(folder, ["pnpm", "exec", *args], seen)

    def workspace_packages(self, directory: str) -> dict[str, list[str]]:
        text = self.read(joined(directory, "pnpm-workspace.yaml")) or ""
        section = re.search(r"(?m)^packages:\s*\n((?:[ \t]+[^\n]*\n?)*)", text)
        if section is None:
            return {}
        patterns = re.findall(r"(?m)^\s+-\s+['\"]?([^'\"\s#]+)", section[1])
        packages: dict[str, list[str]] = {}
        for path in self.names:
            if not path.endswith("/package.json"):
                continue
            folder = posixpath.dirname(path)
            rel = posixpath.relpath(folder, directory)
            if not any(fnmatchcase(rel, p) for p in patterns if not p.startswith("!")) or any(
                fnmatchcase(rel, p[1:]) for p in patterns if p.startswith("!")
            ):
                continue
            name = parsed(self.read(path) or "{}").get("name")
            if isinstance(name, str):
                packages.setdefault(name, []).append(folder)
        return packages

    def script(self, directory: str, args: list[str], seen: frozenset[tuple[str, str]]) -> None:
        if args[:1] == ["run"]:
            args = args[1:]
        if not args or (directory, args[0]) in seen:
            return
        text = self.read(joined(directory, "package.json"))
        scripts = as_table(parsed(text).get("scripts")) if text else dict[str, object]()
        if isinstance(script := scripts.get(args[0]), str):
            self.command(directory, script, seen | {(directory, args[0])})


class FloorCommands(Commands):
    @override
    def accepts_line(self, _line: str) -> bool:
        return _propagates_failure(_line)

    @override
    def accepts_arguments(self, _args: list[str]) -> bool:
        return not _weakens_floor(_args)
