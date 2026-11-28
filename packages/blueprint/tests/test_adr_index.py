"""The opt-in ADR index: `[tool.blueprint.gate] adr-index = true` makes `blueprint gate render` write docs/adr/INDEX.md.

Off by default (no row, no step, no file). On: render writes it, `render --check` fails on a stale or missing one, and the header names
the one command that regenerates it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import adr_index, render

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

COMMAND = "uv run blueprint gate render"


def _adr(root: Path, number: str, slug: str, *, status: str = "accepted", extra: str = "", statement: str = "Use X.") -> None:
    folder = root / "docs/adr"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{number}-{slug}.md").write_text(
        f"---\nid: {number}\ntitle: T{number}\nstatement: {statement}\nconcerns: [gate]\nstatus: {status}\n"
        f"decided_by: owner\nupdated: 2026-11-28\n{extra}---\n\nBody.\n\n## History\n\nNone.\n"
    )


def _repo(root: Path, *, on: bool = True) -> Path:
    flag = "adr-index = true\n" if on else ""
    (root / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "0"\n[tool.blueprint.gate]\n{flag}')
    _adr(root, "0001", "first")
    return root


def test_off_by_default_renders_nothing(tmp_path: Path) -> None:
    root = _repo(tmp_path, on=False)
    assert "docs/adr/INDEX.md" not in render.parts(root)
    assert not [line for line in render.drift(root) if "INDEX" in line]


def test_on_renders_the_index_and_names_the_one_command(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    text = render.parts(root)["docs/adr/INDEX.md"]
    assert f"`{COMMAND}`" in text
    assert "- [0001](0001-first.md) **T0001**: Use X." in text
    assert adr_index.COMMAND == COMMAND


def test_write_creates_it_and_check_passes_then_a_stale_index_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path)
    assert "docs/adr/INDEX.md" in render.write(root)
    assert not [line for line in render.drift(root) if "INDEX" in line]
    _adr(root, "0002", "second")
    assert render.check(root) == 1
    assert "docs/adr/INDEX.md" in capsys.readouterr().err
    render.write(root)
    assert not [line for line in render.drift(root) if "INDEX" in line]


def test_a_missing_index_is_drift(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert any("docs/adr/INDEX.md: missing" in line for line in render.drift(root))


def test_a_repo_without_adrs_renders_no_index(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n[tool.blueprint.gate]\nadr-index = true\n')
    assert "docs/adr/INDEX.md" not in render.parts(tmp_path)


def test_superseded_is_left_out_and_amends_is_shown(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _adr(root, "0002", "second", status="superseded", extra="superseded_by: 0003\n")
    _adr(root, "0003", "third", extra="amends: 0001\n")
    text = adr_index.index(root)
    assert "0002" not in text
    assert "(amends 0001)" in text
    parsed = {a.name: a for a in adr_index.parse_all(root)}
    assert parsed["0002-second.md"].superseded_by == "0003"
    assert parsed["0003-third.md"].amends == ["0001"]


def test_a_dangling_reference_is_drift(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _adr(root, "0002", "second", status="superseded", extra="superseded_by: 0009\n")
    _adr(root, "0003", "third", extra="amends: 0008, 0001\n")
    render.write(root)
    found = "\n".join(render.drift(root))
    assert "0002-second.md: superseded_by 0009 is no ADR" in found
    assert "0003-third.md: amends 0008 is no ADR" in found
    assert "amends 0001 is no ADR" not in found


def test_a_superseded_adr_must_name_its_successor(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _adr(root, "0002", "second", status="superseded")
    render.write(root)
    assert any("0002-second.md: superseded without superseded_by" in line for line in render.drift(root))
