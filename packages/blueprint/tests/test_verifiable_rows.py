"""Category 1 rows (verify by type and lint config, not by test): red on a repo that drops the setting, green on one that keeps it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.concerns.python import verifiable
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_PYREFLY = "pyrefly-errors"
_RUFF = "ruff-rules-kept"
_CORE = "pure-core-imports"
_PLATFORM = "platform-typecheck"


def _row(repo: Repo, name: str, pyproject: str, justfile: str = "check:\n\t@true\n"):
    repo.write("pyproject.toml", f'[project]\nname = "x"\nrequires-python = ">=3.12"\n\n{pyproject}')
    repo.write("uv.lock", "")
    repo.write("justfile", justfile)
    repo.commit()
    return next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == f"stack.python-uv.{name}")


def _errors(*kinds: str) -> str:
    return "[tool.pyrefly.errors]\n" + "".join(f'{k} = "error"\n' for k in kinds)


# -- pyrefly-errors ------------------------------------------------------------------------------------------------------------------------


def test_every_required_pyrefly_kind_as_an_error_passes(repo: Repo) -> None:
    assert _row(repo, _PYREFLY, _errors(*verifiable.PYREFLY_KINDS)).verdict is Verdict.PASSING


def test_a_missing_unused_coroutine_fails_and_is_named(repo: Repo) -> None:
    row = _row(repo, _PYREFLY, _errors(*(k for k in verifiable.PYREFLY_KINDS if k != "unused-coroutine")))
    assert row.verdict is Verdict.FAILING
    assert "unused-coroutine" in row.evidence


def test_a_kind_turned_off_fails_each_of_the_five(repo: Repo) -> None:
    for kind in verifiable.PYREFLY_KINDS:
        kept = [k for k in verifiable.PYREFLY_KINDS if k != kind]
        row = _row(repo, _PYREFLY, _errors(*kept) + f"{kind} = false\n")
        assert row.verdict is Verdict.FAILING, kind
        assert kind in row.evidence


def test_explicit_any_is_not_among_the_required_kinds() -> None:
    assert "explicit-any" not in verifiable.PYREFLY_KINDS  # an owner decision: 535 sites in the shelf's src


# -- ruff-rules-kept -----------------------------------------------------------------------------------------------------------------------


def _ruff(select: str, ignore: str = "[]") -> str:
    return f"[tool.ruff.lint]\nselect = {select}\nignore = {ignore}\n"


_FAMILIES = '["A", "ASYNC", "B", "F", "PLW", "RUF"]'


def test_the_families_holding_every_kept_rule_pass(repo: Repo) -> None:
    assert _row(repo, _RUFF, _ruff(_FAMILIES)).verdict is Verdict.PASSING


def test_all_passes_too(repo: Repo) -> None:
    assert _row(repo, _RUFF, _ruff('["ALL"]')).verdict is Verdict.PASSING


def test_dropping_any_one_family_fails_naming_its_rules(repo: Repo) -> None:
    for family, codes in {"B": "B023", "RUF": "RUF012", "PLW": "PLW0603", "A": "A001", "F": "F811", "ASYNC": "ASYNC"}.items():
        families = [f for f in ("A", "ASYNC", "B", "F", "PLW", "RUF") if f != family]
        row = _row(repo, _RUFF, _ruff(str(families).replace("'", '"')))
        assert row.verdict is Verdict.FAILING, family
        assert codes in row.evidence


def test_ignoring_one_rule_fails_it(repo: Repo) -> None:
    row = _row(repo, _RUFF, _ruff(_FAMILIES, '["B023"]'))
    assert row.verdict is Verdict.FAILING
    assert "B023" in row.evidence


# -- pure-core-imports ---------------------------------------------------------------------------------------------------------------------

_VERIFY = '[tool.blueprint.verify]\npure-core = ["app.core"]\n'
_LINTER = """
[tool.importlinter]
root_package = "app"
include_external_packages = true

[[tool.importlinter.contracts]]
name = "the core is pure"
type = "forbidden"
source_modules = ["app.core"]
forbidden_modules = ["time", "os", "socket", "random", "datetime"]
"""


def test_no_declared_core_passes(repo: Repo) -> None:
    assert _row(repo, _CORE, "").verdict is Verdict.PASSING


def test_a_core_with_the_forbidden_contract_passes(repo: Repo) -> None:
    assert _row(repo, _CORE, _VERIFY + _LINTER).verdict is Verdict.PASSING


def test_a_core_with_no_contract_fails(repo: Repo) -> None:
    row = _row(repo, _CORE, _VERIFY)
    assert row.verdict is Verdict.FAILING
    assert "app.core" in row.evidence


def test_a_contract_missing_one_ambient_module_fails_naming_it(repo: Repo) -> None:
    row = _row(repo, _CORE, _VERIFY + _LINTER.replace('"datetime"', ""))
    assert row.verdict is Verdict.FAILING
    assert "datetime" in row.evidence


def test_a_contract_without_external_packages_fails(repo: Repo) -> None:
    row = _row(repo, _CORE, _VERIFY + _LINTER.replace("include_external_packages = true", ""))
    assert row.verdict is Verdict.FAILING
    assert "include_external_packages" in row.evidence


# -- platform-typecheck --------------------------------------------------------------------------------------------------------------------

_PLATFORMS = '[tool.blueprint.verify]\nplatforms = ["win32", "linux"]\n'
_MYPY = "check:\n\tuv run mypy --platform win32 src\n\tuv run mypy --platform linux src\n"


def test_no_multi_os_claim_is_not_applicable(repo: Repo) -> None:
    assert _row(repo, _PLATFORM, "").verdict is Verdict.NOT_APPLICABLE


def test_a_gate_running_mypy_per_platform_passes(repo: Repo) -> None:
    assert _row(repo, _PLATFORM, _PLATFORMS, _MYPY).verdict is Verdict.PASSING


def test_a_claimed_platform_with_no_mypy_run_fails_naming_it(repo: Repo) -> None:
    row = _row(repo, _PLATFORM, _PLATFORMS, "check:\n\tuv run mypy --platform linux src\n")
    assert row.verdict is Verdict.FAILING
    assert "win32" in row.evidence
