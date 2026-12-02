"""Paths and names are parameters: nothing is read from a consumer's layout."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mutation_prune import Domains, PruneConfig, Workspace, default_state_dir, load_domains

if TYPE_CHECKING:
    from pathlib import Path

DOMAINS_TOML = """
skip = ["tests/conftest.py"]
exclude_marks = ["slow", "macos"]
scenarios = ["tests/usecases/"]

[domains.orders]
modules = ["orders.py", "orders/*"]
"""


def make(tmp_path: Path, source: str = "src/shop", out_dir: Path | None = None, tmp_root: Path | None = None) -> PruneConfig:
    domains = Domains({"orders": ("orders.py",)})
    state = tmp_path / "state"
    return PruneConfig(root=tmp_path, source=source, domains=domains, state_dir=state, env={}, out_dir=out_dir, tmp_root=tmp_root)


def test_the_domains_file_is_read_whole(tmp_path: Path) -> None:
    f = tmp_path / "d.toml"
    f.write_text(DOMAINS_TOML, encoding="utf-8")
    d = load_domains(f)
    assert d.modules("src/shop", "orders") == ["src/shop/orders.py", "src/shop/orders/*"]
    assert d.marks_expr() == "not slow and not macos"
    assert d.skipped("tests/conftest.py::x")
    assert not d.skipped("tests/test_a.py::x")
    assert d.is_scenario("tests/usecases/t.py::x")


def test_package_and_mutmut_source_path_come_from_the_source_parameter(tmp_path: Path) -> None:
    cfg = make(tmp_path)
    assert (cfg.package, cfg.source_parent) == ("shop", "src")
    flat = make(tmp_path, source="shop")
    assert (flat.package, flat.source_parent) == ("shop", ".")


def test_state_is_one_folder_per_checkout_named_by_the_parameter(tmp_path: Path) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    a = default_state_dir(tmp_path / "cache", "shop", one)
    b = default_state_dir(tmp_path / "cache", "shop", two)
    assert a.parent == b.parent == tmp_path / "cache" / "shop"
    assert a != b
    assert a == default_state_dir(tmp_path / "cache", "shop", one)


def test_explicit_out_and_tmp_win(tmp_path: Path) -> None:
    cfg = make(tmp_path, out_dir=tmp_path / "o", tmp_root=tmp_path / "t")
    assert (cfg.out_root(), cfg.tmp()) == (tmp_path / "o", str(tmp_path / "t"))
    assert make(tmp_path).out_root() == tmp_path / ".prune"


def test_workspace_puts_stage_a_names_in_a_and_the_rest_in_b(tmp_path: Path) -> None:
    ws = Workspace(tmp_path, "orders")
    assert ws.stage_dir("a") == ws.stage_dir("a_full") == ws.dom / "a"
    assert ws.stage_dir("b") == ws.stage_dir("verify") == ws.dom / "b"
    assert ws.mutants == ws.dom / "a" / "tree" / "mutants"
