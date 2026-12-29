from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from blueprint import findings, floor

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize(
    ("source", "codes"),
    [
        ("def load() -> object:\n    import torch\n\n    return torch\n", []),
        ("def load() -> object:\n    import torch.nn\n\n    return torch.nn\n", []),
        ("import torch\n\nloaded = torch\n", ["TID253"]),
        ("import torch.nn\n\nloaded = torch.nn\n", ["TID253"]),
        ("def load() -> object:\n    import pathlib\n\n    return pathlib\n", ["PLC0415"]),
        (
            (
                "from __future__ import annotations\n\nfrom typing import TYPE_CHECKING\n\n"
                "if TYPE_CHECKING:\n    from torch import Tensor\n\n\ndef identity(value: Tensor) -> Tensor:\n    return value\n"
            ),
            [],
        ),
        ("def load() -> object:\n    import torch  # " + "noqa: PLC0415\n\n    return torch\n", ["RUF100"]),
    ],
)
def test_the_floor_requires_heavy_imports_to_be_lazy(repo: Repo, source: str, codes: list[str]) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("pyproject.toml", '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n')
    repo.write("src/lazy.py", source)
    found = findings.ruff(repo.root, repo.root, ["src/lazy.py"])
    assert not found.failed, found.failed
    assert not found.warnings, found.warnings
    assert [rule.removeprefix("ruff:") for rule, _ in found.lines] == codes
