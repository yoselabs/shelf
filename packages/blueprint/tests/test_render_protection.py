"""Rendered recipes retain provenance; ambiguous parts refuse the whole render or init."""

from __future__ import annotations

import shutil
import subprocess
from hashlib import sha256
from typing import TYPE_CHECKING

import pytest
from blueprint import init, render
from blueprint.__main__ import main

from packages.blueprint.tests.apply_support import apply_plan

if TYPE_CHECKING:
    from pathlib import Path


def _part_repo(root: Path) -> Path:
    (root / "pyproject.toml").write_text('[project]\nname = "example"\nversion = "0"\n')
    (root / "uv.lock").touch()
    return root


def _part_snapshot(root: Path) -> dict[str, bytes | None]:
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


def test_fresh_parts_hash_the_final_body_and_import_in_just(tmp_path: Path) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    for name, text in render.parts(root).items():
        if name.endswith(".just"):
            header, body = text.split("\n", 1)
            assert header.startswith("#")
            digest = sha256(body.encode()).hexdigest()[:16]
            assert header == f"# rendered by `blueprint gate render` sha256={digest}: never edit"
            assert (root / name).read_text() == text
    if just := shutil.which("just"):
        result = subprocess.run(
            [just, "--dump", "--dump-format", "json"], cwd=root, capture_output=True, text=True, check=False, timeout=30
        )
        assert result.returncode == 0, result.stderr
    before = _part_snapshot(root)
    mtimes = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    assert render.write(root) == []
    assert _part_snapshot(root) == before
    assert {p: p.stat().st_mtime_ns for p in root.rglob("*")} == mtimes


def test_step_inputs_and_generated_parts_carry_one_never_edit_header(tmp_path: Path) -> None:
    root = _part_repo(tmp_path)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "example"\nversion = "0"\n'
        '[[tool.blueprint.gate.generated]]\nname = "schema"\ncommand = "echo {out}"\noutputs = ["schema.json"]\n'
    )
    rendered = render.parts(root)
    for name in (f"{render.FOLDER}/generated.just", render.INPUTS_PART):
        assert rendered[name].count("never edit") == 1, name


@pytest.mark.parametrize("command", ["render", "init"])
@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize("damage", ["body", "legacy", "hash", "crlf"])
def test_ambiguous_parts_refuse_all_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, damage: str, *, stale: bool
) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    source = root / ".config/blueprint/python.just"
    text = source.read_text()
    target = source.with_name("retired.just") if stale else source
    if damage == "legacy":
        text = "custom:\n    echo mine\n"
    elif damage == "hash":
        text = text.replace("sha256=", "sha256=broken")
    elif damage == "crlf":
        text = text.replace("\n", "\r\n")
    else:
        text += "\ncustom:\n    echo mine\n"
    target.write_bytes(text.encode())
    (root / ".config/blueprint/base.just").unlink()
    (root / "justfile").write_text("# Keep my recipes\n")
    before = _part_snapshot(root)
    code = apply_plan(root, {"PATH": ""}, hooks=False, beads=False) if command == "init" else main(["gate", "render", "--repo", str(root)])
    assert code == 2
    reason = (
        "legacy part, cannot tell an edit from an update; reconcile then render"
        if damage == "legacy"
        else f"edited part {target.relative_to(root).as_posix()}: kept; reconcile then render"
    )
    assert reason in capsys.readouterr().err
    assert reason in "\n".join(render.drift(root))
    assert render.check(root) == 2
    assert "own justfile" in capsys.readouterr().err
    assert _part_snapshot(root) == before


def test_unedited_parts_roll_forward_and_stale_parts_are_deleted(tmp_path: Path) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    base = root / ".config/blueprint/base.just"
    original = base.read_text()
    retired = base.with_name("retired.just")
    retired.write_text(original)
    manifest = root / "pyproject.toml"
    manifest.write_text(manifest.read_text() + '\n[tool.blueprint.gate]\nsteps = ["custom"]\n')
    changed = render.write(root)
    assert ".config/blueprint/base.just" in changed
    assert ".config/blueprint/retired.just (removed)" in changed
    assert not retired.exists()
    assert base.read_text() != original
    assert render.write(root) == []


def test_equal_legacy_parts_are_adopted_once(tmp_path: Path) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    target = root / ".config/blueprint/python.just"
    hashed = target.read_text()
    target.write_text(hashed.partition("\n")[2])
    assert render.write(root) == [".config/blueprint/python.just"]
    assert target.read_text() == hashed
    assert render.write(root) == []


def test_init_refuses_legacy_parts_changed_by_its_planned_manifest_before_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    target = root / ".config/blueprint/base.just"
    target.write_text(target.read_text().partition("\n")[2])
    before = _part_snapshot(root)
    assert apply_plan(root, {"PATH": ""}, hooks=False, beads=False) == 2
    assert "legacy part, cannot tell an edit from an update; reconcile then render" in capsys.readouterr().err
    assert _part_snapshot(root) == before


@pytest.mark.parametrize("command", ["render", "init"])
def test_case_variant_part_refuses_before_writing_or_unlinking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    target = root / ".config/blueprint/base.just"
    # Simulate a case-preserving, case-insensitive directory enumeration on every filesystem.
    present = render._present(root)
    monkeypatch.setattr(render, "_present", lambda _repo: [n.replace("/base.just", "/Base.just") for n in present])
    before = _part_snapshot(root)
    code = apply_plan(root, {"PATH": ""}, hooks=False, beads=False) if command == "init" else main(["gate", "render", "--repo", str(root)])
    assert code == 2
    assert "case-variant part .config/blueprint/Base.just" in capsys.readouterr().err
    assert target.is_file()
    assert _part_snapshot(root) == before


@pytest.mark.parametrize("damage", ["equal", "hashed", "edited", "crlf"])
def test_old_folder_part_is_removed_only_with_provenance(tmp_path: Path, capsys: pytest.CaptureFixture[str], damage: str) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    hashed = (root / ".config/blueprint/python.just").read_text()
    body = hashed.partition("\n")[2]
    old = root / ".blueprint/python.just"
    old.parent.mkdir()
    text = {"equal": body, "hashed": hashed, "edited": body + "# edited\n", "crlf": body.replace("\n", "\r\n")}[damage]
    old.write_bytes(text.encode())
    before = _part_snapshot(root)
    code = main(["gate", "render", "--repo", str(root)])
    if damage in {"equal", "hashed"}:
        assert code == 0
        assert not old.exists()
        assert render.check(root) == 0
    else:
        assert code == 2
        assert "legacy part" in capsys.readouterr().err
        assert _part_snapshot(root) == before


def test_init_refuses_a_legacy_part_removed_by_the_plan_before_moving_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _part_repo(tmp_path)
    manifest = root / "pyproject.toml"
    original = manifest.read_text() + "\n[tool.shelf-size]\nfile-lines = 800\n"
    manifest.write_text(original)
    render.write(root)
    target = root / ".config/blueprint/guards.just"
    target.write_text(target.read_text().partition("\n")[2])
    (root / "blueprint.toml").write_text('phase = "early"\n')
    # A planned manifest can remove a rendered part as well as add/change one.
    planned = original.partition("\n[tool.shelf-size]")[0]
    monkeypatch.setattr(init, "_planned_preset", lambda _repo: (planned, ["tool.shelf-size"]))
    before = _part_snapshot(root)
    assert apply_plan(root, {"PATH": ""}, hooks=False, beads=False) == 2
    assert "legacy part" in capsys.readouterr().err
    assert _part_snapshot(root) == before
    assert (root / "blueprint.toml").is_file()
    assert not (root / ".config/blueprint.toml").exists()


@pytest.mark.parametrize("command", ["render", "render-check"])
@pytest.mark.parametrize("part", ["python.just", "step-inputs.toml"])
def test_refused_parts_give_recovery_steps(tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, part: str) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    target = root / render.FOLDER / part
    target.write_text(target.read_text() + "# owner edit\n")
    before = _part_snapshot(root)
    assert main(["gate", "render", "--repo", str(root), *(["--check"] if command == "render-check" else [])]) == 2
    message = capsys.readouterr().err
    assert f"move custom recipes to the repo's own justfile, delete {render.FOLDER}/{part}, then rerun blueprint gate render" in message
    assert "git diff" not in message
    assert "Run `uv run blueprint gate render` and commit" not in message
    assert _part_snapshot(root) == before


def test_step_inputs_adopts_equal_legacy_and_removes_only_proven_stale_parts(tmp_path: Path) -> None:
    root = _part_repo(tmp_path)
    render.write(root)
    target = root / render.INPUTS_PART
    stamped = target.read_text()
    assert stamped.startswith("# rendered by `blueprint gate render` sha256=")
    target.write_text(stamped.partition("\n")[2])
    assert render.write(root) == [render.INPUTS_PART]
    old = root / ".blueprint/step-inputs.toml"
    old.parent.mkdir()
    old.write_text(stamped + "# owner edit\n")
    with pytest.raises(ModuleNotFoundError, match=r"step-inputs\.toml"):
        render.write(root)
    old.write_text(stamped)
    assert render.write(root) == [".blueprint/step-inputs.toml (removed)"]
