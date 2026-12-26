from pathlib import Path

from tools.catalog import catalog

_ROOT = Path(__file__).resolve().parent.parent


def test_ontology_indexes_are_fresh() -> None:
    for path, expected in catalog.projections().items():
        assert path.exists(), f"{path} missing — run `just catalog`"
        assert path.read_text() == expected, f"{path} is stale — run `just catalog`"


def test_no_orphaned_software() -> None:
    use_cases = catalog.load(_ROOT / "use-cases")
    for manifest in catalog.load(_ROOT / "catalog"):
        consumers = catalog._active_consumers(str(manifest["name"]), use_cases)
        assert consumers, f"{manifest['name']} is orphaned — no active use-case (Article VIII)"
