from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo


_HELP_ROW = "stack.python-uv.cli-help-tested"


def _help_row(repo: Repo, scripts: str) -> tuple[Verdict, str]:
    repo.write("pyproject.toml", f'[project]\nname = "x"\n\n[project.scripts]\n{scripts}')
    repo.write("uv.lock", "")
    repo.commit()
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _HELP_ROW)
    return row.verdict, row.evidence


def test_each_console_script_needs_a_test_running_it_with_help(repo: Repo) -> None:
    repo.write("tests/test_cli.py", 'def test_help(run):\n    assert run("tool", "--help").code == 0\n')
    verdict, evidence = _help_row(repo, 'tool = "x.cli:main"\nserve = "x.serve:main"\n')
    assert verdict is Verdict.FAILING
    assert "serve" in evidence
    assert "tool," not in evidence


def test_scripts_with_help_tests_pass(repo: Repo) -> None:
    repo.write("tests/test_cli.py", 'import subprocess\nsubprocess.run(["tool", "--help"], check=True)\n')
    assert _help_row(repo, 'tool = "x.cli:main"\n')[0] is Verdict.PASSING


@pytest.mark.parametrize("tracker_commit", [False, True])
def test_a_new_uncommitted_package_can_prove_its_cli_help(repo: Repo, *, tracker_commit: bool) -> None:
    if tracker_commit:
        repo.write(".beads/config.yaml", "no-git-ops: true\n")
        repo.git("add", ".beads")
        repo.git("commit", "-m", "bd init: initialize beads issue tracking")
    repo.write("pyproject.toml", '[project]\nname = "fresh"\n[project.scripts]\nfresh = "fresh:main"\n')
    repo.write("uv.lock", "")
    repo.write("tests/test_cli.py", 'run("fresh", "--help")\n')
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _HELP_ROW)
    assert row.verdict is Verdict.PASSING


def test_a_repo_without_console_scripts_has_nothing_to_help(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("uv.lock", "")
    repo.commit()
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _HELP_ROW)
    assert row.verdict is Verdict.NOT_APPLICABLE


def test_a_workspace_members_console_scripts_count_too(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "root"\n\n[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    repo.write("uv.lock", "")
    repo.write("packages/tool/pyproject.toml", '[project]\nname = "tool"\n\n[project.scripts]\ntool = "tool.cli:main"\n')
    repo.commit()
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _HELP_ROW)
    assert row.verdict is Verdict.FAILING
    assert "tool" in row.evidence


_PARSING_SCRIPT = "import argparse\n\ndef main():\n    argparse.ArgumentParser().parse_args()\n\nif __name__ == '__main__':\n    main()\n"


def _direct_row(repo: Repo) -> tuple[Verdict, str]:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("uv.lock", "")
    repo.commit()
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _HELP_ROW)
    return row.verdict, row.evidence


def test_a_directly_run_script_that_parses_arguments_needs_a_help_test(repo: Repo) -> None:
    repo.write("tools/x.py", _PARSING_SCRIPT)
    verdict, evidence = _direct_row(repo)
    assert verdict is Verdict.FAILING
    assert "tools/x.py" in evidence


def test_a_test_running_the_script_with_help_passes(repo: Repo) -> None:
    repo.write("tools/x.py", _PARSING_SCRIPT)
    repo.write("tests/test_x.py", 'import subprocess\nsubprocess.run(["python", "tools/x.py", "--help"], check=True)\n')
    assert _direct_row(repo)[0] is Verdict.PASSING


def test_unparseable_authored_source_cannot_hide_a_direct_command(repo: Repo) -> None:
    repo.write("tools/broken.py", "def broken(:\n")
    verdict, evidence = _direct_row(repo)
    assert verdict in {Verdict.NOT_CHECKED, Verdict.FAILING}
    assert "tools/broken.py" in evidence
    assert "syntax" in evidence.lower()


def test_broken_sample_source_does_not_prevent_help_judgment(repo: Repo) -> None:
    repo.write("tests/fixtures/broken.py", "def broken(:\n")
    repo.write("evals/parse/fixtures/broken.py", "def broken(:\n")
    repo.write("tools/x.py", _PARSING_SCRIPT)
    repo.write("tests/test_x.py", 'run("tools/x.py", "--help")\n')
    assert _direct_row(repo)[0] is Verdict.PASSING


@pytest.mark.parametrize(
    ("answer", "expected"),
    [("[]", Verdict.NOT_APPLICABLE), ('["tools/future.py"]', Verdict.FAILING), ("{}", Verdict.NOT_CHECKED)],
)
def test_newer_syntax_is_judged_by_the_declared_interpreter(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, answer: str, expected: Verdict
) -> None:
    repo.write("tools/future.py", 'value = t"template"\n')
    repo.write(".python-version", "3.13\n")
    target = repo.bin_dir / "target-python"
    repo.fake_tool(target, answer)
    repo.fake_tool(repo.bin_dir / "uv", str(target))
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert _direct_row(repo)[0] is expected


def test_a_main_script_that_parses_nothing_is_not_a_command(repo: Repo) -> None:
    repo.write("tools/y.py", "def main():\n    print('hi')\n\nif __name__ == '__main__':\n    main()\n")
    assert _direct_row(repo)[0] is Verdict.NOT_APPLICABLE


def test_typer_counts_as_parsing(repo: Repo) -> None:
    repo.write("tools/b.py", "import typer\nif __name__ == '__main__':\n    typer.run(print)\n")
    verdict, evidence = _direct_row(repo)
    assert verdict is Verdict.FAILING
    assert "tools/b.py" in evidence


def test_a_script_under_tests_is_not_counted(repo: Repo) -> None:
    repo.write("tests/helper.py", _PARSING_SCRIPT)
    assert _direct_row(repo)[0] is Verdict.NOT_APPLICABLE


def test_an_internal_entry_script_with_a_fixed_argv_is_not_a_command(repo: Repo) -> None:
    repo.write("tools/hook.py", 'import sys\n\nif __name__ == "__main__":\n    print(sys.argv[1])\n')
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("uv.lock", "")
    repo.commit()
    row = next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _HELP_ROW)
    assert row.verdict is Verdict.NOT_APPLICABLE


def _override(repo: Repo, scope: str) -> None:
    repo.write(
        ".config/blueprint.toml",
        f'[[override]]\nid = "{_HELP_ROW}"\nscope = "{scope}"\nreason = "archived"\ndecided_by = "owner"\nexpires = 2099-01-01\n',
    )


def test_a_folder_scoped_override_excuses_every_script_under_it(repo: Repo) -> None:
    repo.write("archive/a/verify/mutate.py", _PARSING_SCRIPT)
    repo.write("archive/b/run.py", _PARSING_SCRIPT)
    _override(repo, "archive/")
    verdict, evidence = _direct_row(repo)
    assert verdict is Verdict.PASSING, evidence


def test_a_folder_override_excuses_no_script_outside_it(repo: Repo) -> None:
    repo.write("archive/a.py", _PARSING_SCRIPT)
    repo.write("tools/b.py", _PARSING_SCRIPT)
    _override(repo, "archive/")
    verdict, evidence = _direct_row(repo)
    assert verdict is Verdict.FAILING
    assert "tools/b.py" in evidence
    assert "archive/a.py" not in evidence


def test_an_unrelated_help_test_does_not_credit_a_short_stem_script(repo: Repo) -> None:
    repo.write("tools/a.py", _PARSING_SCRIPT)
    repo.write("tests/test_other.py", 'def test_x(run):\n    assert run("other", "--help").code == 0  # a banana\n')
    verdict, evidence = _direct_row(repo)
    assert verdict is Verdict.FAILING
    assert "tools/a.py" in evidence


def test_a_stem_as_a_whole_word_in_an_argv_credits_the_script(repo: Repo) -> None:
    repo.write("tools/a.py", _PARSING_SCRIPT)
    repo.write("tests/test_a.py", 'import subprocess\nsubprocess.run(["python", "-m", "a", "--help"], check=True)\n')
    assert _direct_row(repo)[0] is Verdict.PASSING
