from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import any_sandbox
import pytest
from any_sandbox import Box, UnenforceableError, check, credential_paths, profile, require, run, wrap

if TYPE_CHECKING:
    from collections.abc import Sequence

PY = Path(sys.executable).parent
ENV = {"PATH": str(PY)}
_MAC = sys.platform == "darwin"


def py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def write(path: Path) -> list[str]:
    return py(f"open({str(path)!r}, 'w').write('hi')")


def read(path: Path) -> list[str]:
    return py(f"print(open({str(path)!r}).read(), end='')")


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    work, other, home = tmp_path / "work", tmp_path / "other", tmp_path / "home"
    for d in (work, other, home / ".ssh"):
        d.mkdir(parents=True)
    (home / ".ssh" / "id_rsa").write_text("PRIVATE", encoding="utf-8")
    (other / "note.txt").write_text("readable", encoding="utf-8")
    return {"work": work, "other": other, "home": home}


def attempt(box: Box, command: list[str], *, env: dict[str, str] = ENV, cwd: Path | None = None) -> subprocess.CompletedProcess[str] | None:
    if _MAC:
        return run(box, command, env=env, cwd=cwd)
    with pytest.raises(UnenforceableError):
        run(box, command, env=env, cwd=cwd)
    return None


def boxed(w: dict[str, Path], command: list[str]) -> subprocess.CompletedProcess[str] | None:
    box = Box(writable=(w["work"],), hidden=credential_paths(w["home"]), temp=False)
    return attempt(box, command, cwd=w["work"])


def test_the_writable_folder_is_writable(world: dict[str, Path]) -> None:
    r = boxed(world, write(world["work"] / "out.txt"))
    if r is None:
        assert not (world["work"] / "out.txt").exists()
        return
    assert r.returncode == 0, r.stderr
    assert (world["work"] / "out.txt").read_text() == "hi"


def test_a_write_outside_the_writable_folder_is_denied(world: dict[str, Path]) -> None:
    r = boxed(world, write(world["other"] / "out.txt"))
    assert not (world["other"] / "out.txt").exists()
    if r is None:
        return
    assert r.returncode != 0
    assert "not permitted" in r.stderr


def test_a_credential_file_cannot_be_read_but_other_files_can(world: dict[str, Path]) -> None:
    denied = boxed(world, read(world["home"] / ".ssh" / "id_rsa"))
    allowed = boxed(world, read(world["other"] / "note.txt"))
    if denied is None or allowed is None:
        assert denied is allowed
        return
    assert denied.returncode != 0
    assert "PRIVATE" not in denied.stdout
    assert allowed.stdout == "readable"


def test_an_env_file_is_denied_but_its_example_is_not(world: dict[str, Path]) -> None:
    (world["work"] / ".env").write_text("TOKEN=x", encoding="utf-8")
    (world["work"] / ".env.example").write_text("TOKEN=", encoding="utf-8")
    denied = boxed(world, read(world["work"] / ".env"))
    allowed = boxed(world, read(world["work"] / ".env.example"))
    if denied is None or allowed is None:
        assert denied is allowed
        return
    assert denied.returncode != 0
    assert allowed.stdout == "TOKEN="


def test_the_network_is_denied(world: dict[str, Path]) -> None:
    r = boxed(world, py("import socket; socket.create_connection(('127.0.0.1', 9), timeout=3)"))
    if r is None:
        return
    assert "not permitted" in r.stderr, r.stderr


def test_a_frozen_folder_inside_a_writable_one_stays_read_only(world: dict[str, Path]) -> None:
    scratch = world["work"] / ".scratch"
    scratch.mkdir()
    box = Box(writable=(scratch,), frozen=(world["work"],), temp=False)
    inside = attempt(box, write(scratch / "a"))
    outside = attempt(box, write(world["work"] / "b"))
    assert not (world["work"] / "b").exists()
    if inside is None or outside is None:
        assert not (scratch / "a").exists()
        return
    assert inside.returncode == 0
    assert outside.returncode != 0


def test_the_child_gets_exactly_the_env_it_is_given(world: dict[str, Path]) -> None:
    env = {**ENV, "HOME": str(world["home"]), "KEEP_ME": "k"}
    box = Box(writable=(world["work"],), temp=False)
    code = "import os; print(sorted(k for k in os.environ if k in {'KEEP_ME','GITHUB_TOKEN','OTHER'}))"
    r = attempt(box, py(code), env=env)
    if r is None:
        return
    assert r.stdout.strip() == "['KEEP_ME']"


def test_only_macos_passes_its_own_probe_and_every_other_machine_is_refused() -> None:
    assert (check() is None) == _MAC
    if check() is None:
        require()
        return
    with pytest.raises(UnenforceableError):
        require()


@pytest.mark.parametrize("system", ["linux", "win32", "freebsd14"])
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
