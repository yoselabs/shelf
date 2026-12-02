"""A mutant's changed line maps to the statement coverage recorded it under; mutmut's config comes from the parameters."""

from __future__ import annotations

from pathlib import Path

from mutation_prune import Domains, PruneConfig
from mutation_prune.mutants import mutmut_section, statement_spans, toml_list

SRC = """def f(a,
      b):
    x = call(
        a,
        b,
    )
    if x:
        return 1
    return 2
"""


def test_a_multi_line_statement_is_one_span_and_a_compound_header_stops_at_its_body() -> None:
    spans = statement_spans(SRC)
    assert spans[4] == {3, 4, 5, 6}
    assert spans[7] == {7}
    assert spans[1] == {1, 2}


def test_the_mutmut_section_is_built_from_the_parameters() -> None:
    cfg = PruneConfig(
        root=Path(),
        source="lib/shop",
        domains=Domains({}),
        state_dir=Path("state"),
        env={},
        also_copy=("README.md", "policies/"),
    )
    text = mutmut_section(cfg, ["lib/shop/orders.py"])
    assert 'source_paths = ["lib"]' in text
    assert 'only_mutate = ["lib/shop/orders.py"]' in text
    assert 'also_copy = ["README.md", "policies/"]' in text
    assert toml_list(["a"]) == '["a"]'
