from __future__ import annotations

import ast
import json
import socket
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import any_sandbox
import pytest
from any_sandbox import Box, UnenforceableError, bwrap_args, check, credential_paths, profile, require, run, wrap
from any_sandbox.bwrap import temp_dirs

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

PY = Path(sys.executable).parent
ENV = {"PATH": str(PY)}


def py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def write(path: Path) -> list[str]:
    return py(f"open({str(path)!r}, 'w').write('hi')")


def read(path: Path) -> list[str]:
    return py(f"print(open({str(path)!r}).read(), end='')")


@pytest.fixture(scope="session")
def enforcing() -> None:
    assert check() is None


@pytest.fixture
def listener() -> Iterator[int]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        yield s.getsockname()[1]


def connect(port: int) -> list[str]:
    return py(f"import socket; socket.create_connection(('127.0.0.1', {port}), timeout=3)")


@pytest.fixture
def world(tmp_path: Path, enforcing: None) -> dict[str, Path]:
    work, other, home = tmp_path / "work", tmp_path / "other", tmp_path / "home"
    for d in (work, other, home / ".ssh"):
        d.mkdir(parents=True)
    (home / ".ssh" / "id_rsa").write_text("PRIVATE", encoding="utf-8")
    (other / "note.txt").write_text("readable", encoding="utf-8")
    return {"work": work, "other": other, "home": home}


def boxed(w: dict[str, Path], command: list[str]) -> subprocess.CompletedProcess[str]:
    box = Box(writable=(w["work"],), hidden=credential_paths(w["home"]), temp=False)
    return run(box, command, env=ENV, cwd=w["work"])


def test_the_writable_folder_is_writable(world: dict[str, Path]) -> None:
    r = boxed(world, write(world["work"] / "out.txt"))
    assert r.returncode == 0, r.stderr
    assert (world["work"] / "out.txt").read_text() == "hi"


def test_a_write_outside_the_writable_folder_is_denied(world: dict[str, Path]) -> None:
    r = boxed(world, write(world["other"] / "out.txt"))
    assert r.returncode != 0
    assert "PermissionError" in r.stderr or "Read-only" in r.stderr, r.stderr
    assert not (world["other"] / "out.txt").exists()


def test_a_credential_file_cannot_be_read_but_other_files_can(world: dict[str, Path]) -> None:
    denied = boxed(world, read(world["home"] / ".ssh" / "id_rsa"))
    assert denied.returncode != 0
    assert "PRIVATE" not in denied.stdout
    assert boxed(world, read(world["other"] / "note.txt")).stdout == "readable"


def test_an_env_file_is_denied_but_its_example_is_not(world: dict[str, Path]) -> None:
    (world["work"] / ".env").write_text("TOKEN=x", encoding="utf-8")
    (world["work"] / ".env.example").write_text("TOKEN=", encoding="utf-8")
    assert boxed(world, read(world["work"] / ".env")).returncode != 0
    assert boxed(world, read(world["work"] / ".env.example")).stdout == "TOKEN="


def test_the_network_is_off_unless_the_box_turns_it_on(world: dict[str, Path], listener: int) -> None:
    off = boxed(world, connect(listener))
    assert off.returncode != 0
    assert "Error" in off.stderr, off.stderr
    on = run(Box(writable=(world["work"],), temp=False, network="on"), connect(listener), env=ENV)
    assert on.returncode == 0, on.stderr


def test_a_frozen_folder_inside_a_writable_one_stays_read_only(world: dict[str, Path]) -> None:
    scratch = world["work"] / ".scratch"
    scratch.mkdir()
    box = Box(writable=(scratch,), frozen=(world["work"],), temp=False)
    assert run(box, write(scratch / "a"), env=ENV).returncode == 0
    assert run(box, write(world["work"] / "b"), env=ENV).returncode != 0


def test_a_reopened_folder_inside_a_hidden_one_is_read_and_written(world: dict[str, Path]) -> None:
    cache = world["home"] / ".ssh" / "cache"
    cache.mkdir()
    (cache / "kept").write_text("kept", encoding="utf-8")
    box = Box(writable=(world["work"],), hidden=credential_paths(world["home"]), reopened=(cache,), temp=False)
    assert run(box, read(cache / "kept"), env=ENV).stdout == "kept"
    assert run(box, write(cache / "new"), env=ENV).returncode == 0
    assert (cache / "new").read_text() == "hi"
    assert run(box, read(world["home"] / ".ssh" / "id_rsa"), env=ENV).returncode != 0


def test_a_hidden_file_cannot_be_read_or_replaced(world: dict[str, Path]) -> None:
    token = world["work"] / "token"
    token.write_text("PRIVATE", encoding="utf-8")
    box = Box(writable=(world["work"],), hidden=(token,), temp=False)
    r = run(box, read(token), env=ENV)
    assert r.returncode != 0
    assert "PRIVATE" not in r.stdout
    assert run(box, write(token), env=ENV).returncode != 0
    assert token.read_text() == "PRIVATE"


def test_an_env_file_deep_in_the_writable_folder_is_denied(world: dict[str, Path]) -> None:
    deep = world["work"] / "a" / "b"
    deep.mkdir(parents=True)
    (deep / ".env.production").write_text("TOKEN=x", encoding="utf-8")
    r = boxed(world, read(deep / ".env.production"))
    assert r.returncode != 0
    assert "TOKEN" not in r.stdout


def test_the_temp_folders_are_writable_only_when_the_box_keeps_them(world: dict[str, Path], tmp_path: Path) -> None:
    out = tmp_path / "left-in-temp"
    assert run(Box(writable=(world["work"],), temp=False), write(out), env=ENV).returncode != 0
    assert run(Box(writable=(world["work"],), temp=True), write(out), env=ENV).returncode == 0


def test_the_child_gets_exactly_the_env_it_is_given(world: dict[str, Path]) -> None:
    env = {**ENV, "HOME": str(world["home"]), "KEEP_ME": "k"}
    box = Box(writable=(world["work"],), temp=False)
    code = "import os; print(sorted(k for k in os.environ if k in {'KEEP_ME','GITHUB_TOKEN','OTHER'}))"
    r = run(box, py(code), env=env)
    assert r.stdout.strip() == "['KEEP_ME']"


def test_the_machine_here_passes_its_own_probe(enforcing: None) -> None:
    assert check() is None
    require()


@pytest.mark.parametrize("system", ["win32", "freebsd14"])
def test_another_system_is_refused_with_a_typed_error_and_nothing_runs(
    system: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        msg = "must not run"
        raise AssertionError(msg)

    monkeypatch.setattr(subprocess, "run", never)
    monkeypatch.setattr(sys, "platform", system)
    box = Box(writable=(tmp_path,))
    assert system in (check() or "")
    with pytest.raises(UnenforceableError, match=system):
        require()
    with pytest.raises(UnenforceableError, match=system):
        wrap(box, ["true"])
    with pytest.raises(UnenforceableError, match=system):
        run(box, ["true"], env={})


def test_linux_without_bwrap_is_refused_and_nothing_runs() -> None:
    def never(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        msg = "must not run"
        raise AssertionError(msg)

    reason = check(platform="linux", runner=never, places=("/nowhere/bwrap",))
    assert reason is not None
    assert "looked at /nowhere/bwrap" in reason
    with pytest.raises(UnenforceableError, match="bubblewrap"):
        require(platform="linux", runner=never, places=("/nowhere/bwrap",))


def test_linux_discovers_the_nixos_system_bwrap(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = "/run/current-system/sw/bin/bwrap"

    def is_tool(path: Path) -> bool:
        return str(path) == tool

    monkeypatch.setattr(Path, "is_file", is_tool)
    ran: list[Sequence[str]] = []

    def fine(args: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        ran.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    assert check(platform="linux", runner=fine) is None
    (probe,) = ran
    assert probe[0] == probe[-2] == tool


def test_linux_where_bwrap_cannot_make_its_namespaces_is_refused_with_bwraps_own_words(tmp_path: Path) -> None:
    (tmp_path / "bwrap").touch()

    def blocked(args: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, "", "bwrap: No permissions to create new namespace, likely because ...")

    reason = check(platform="linux", runner=blocked, places=("/nowhere/bwrap", str(tmp_path / "bwrap")))
    assert reason is not None
    assert "bwrap exited 1" in reason
    assert "No permissions to create new namespace" in reason


def test_the_linux_probe_runs_a_no_op_under_the_same_isolation_a_box_gets(tmp_path: Path) -> None:
    ran: list[Sequence[str]] = []
    (tmp_path / "bwrap").touch()

    def fine(args: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        ran.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    assert check(platform="linux", runner=fine, places=(str(tmp_path / "bwrap"),)) is None
    (probe,) = ran
    assert probe[0] == probe[-2] == str(tmp_path / "bwrap")
    assert list(probe[1 : probe.index("--")]) == bwrap_args(Box(writable=(tmp_path / "absent",), temp=False))


def test_a_probe_that_fails_is_reported_not_swallowed() -> None:
    def broken(args: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 71, "", "sandbox_apply: Operation not permitted")

    reason = check(platform="darwin", runner=broken)
    assert reason is not None
    assert "71" in reason
    assert "Operation not permitted" in reason

    def missing(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(args)

    assert "could not run" in (check(platform="darwin", runner=missing) or "")


def test_the_profile_names_what_it_denies(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    text = profile(Box(writable=(root / "w",), hidden=(root / "h",), frozen=(root / "f",), temp=False))
    assert "(deny network-outbound (remote ip))" in text
    assert str(root / "h") in text
    assert str(root / "w") in text
    assert "/private/tmp" not in text
    assert "/private/tmp" in profile(Box(writable=(tmp_path,)))


def test_the_profile_denies_the_network_unless_the_box_turns_it_on(tmp_path: Path) -> None:
    assert "(deny network-outbound (remote ip))" in profile(Box(writable=(tmp_path,), network="off"))
    assert "network" not in profile(Box(writable=(tmp_path,), network="on"))


def test_a_box_refuses_a_network_setting_it_does_not_know(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="network"):
        Box(writable=(tmp_path,), **json.loads('{"network": "some"}'))


def pairs(args: list[str], flag: str) -> list[str]:
    return [args[i + 1] for i, x in enumerate(args) if x == flag]


def test_the_bwrap_arguments_name_what_the_box_opens_and_hides(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    for d in ("w/sub/.env.local", "h", "f", "h/cache"):
        (root / d).mkdir(parents=True)
    for f in ("w/.env", "w/.env.example", "w/sub/.env.prod", "token"):
        (root / f).write_text("x", encoding="utf-8")
    box = Box(
        writable=(root / "w", root / "absent"),
        hidden=(root / "h", root / "token", root / "gone"),
        frozen=(root / "f",),
        reopened=(root / "h" / "cache",),
        temp=False,
    )
    args = bwrap_args(box)
    assert args[:3] == ["--unshare-all", "--cap-drop", "ALL"]
    assert pairs(args, "--bind") == [str(root / "h" / "cache"), str(root / "w"), str(root / "h" / "cache")]
    assert pairs(args, "--ro-bind") == ["/", str(root / "f"), "/dev/null", "/dev/null", "/dev/null"]
    assert pairs(args, "--tmpfs") == [str(root / "h"), str(root / "w" / "sub" / ".env.local")]
    assert sorted(args[i + 2] for i, x in enumerate(args) if x == "--ro-bind" and args[i + 1] == "/dev/null") == sorted(
        str(root / x) for x in ("token", "w/.env", "w/sub/.env.prod")
    )
    assert args.index("--tmpfs") < len(args) - args[::-1].index(str(root / "h" / "cache"))
    assert "--bind-try" not in args
    assert "--share-net" not in args
    assert not any("absent" in x or "gone" in x or "example" in x for x in args)


def test_the_bwrap_arguments_keep_temp_and_share_the_network_only_when_the_box_says_so(tmp_path: Path) -> None:
    args = bwrap_args(Box(writable=(tmp_path,), network="on"))
    assert "--share-net" in args
    assert pairs(args, "--bind-try") == list(temp_dirs())


def test_a_reopened_folder_in_a_frozen_one_comes_back_read_only(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    (root / "h" / "cache").mkdir(parents=True)
    args = bwrap_args(Box(writable=(), hidden=(root / "h",), frozen=(root,), reopened=(root / "h" / "cache",), temp=False))
    assert args[-3:] == ["--ro-bind", str(root / "h" / "cache"), str(root / "h" / "cache")]


def test_credential_paths_are_under_the_given_home() -> None:
    paths = credential_paths(Path("/h"))
    assert Path("/h/.ssh") in paths
    assert all(str(p).startswith("/h/") for p in paths)


def test_a_box_needs_absolute_folders() -> None:
    with pytest.raises(ValueError, match="absolute"):
        Box(writable=(Path("rel"),))


_CONSUMERS = {"a2kay", "a2web", "a2kit", "a2db", "a2atlassian", "lifesim", "taskloop", "delegate", "yosefactory"}


def test_imports_no_consumer() -> None:
    offenders: list[str] = []
    for source in Path(any_sandbox.__file__).parent.parent.glob("any_sandbox/*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                offenders.extend(alias.name for alias in node.names if alias.name.split(".")[0] in _CONSUMERS)
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in _CONSUMERS:
                offenders.append(node.module)
    assert offenders == []
