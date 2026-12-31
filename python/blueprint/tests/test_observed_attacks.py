from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from python.blueprint.tests.observed_cycle import HEAD as _BASE_HEAD
from python.blueprint.tests.observed_cycle import Cycle

from blueprint import gate_observed, gate_units, unit_runner

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_HEAD = _BASE_HEAD + "def r(s):\n    return s[::-1]\n\n\n"
_BODY = "def test_it():\n    load('data/value.txt')\n"


def _indent(code: str) -> str:
    return "".join(f"    {line}\n" for line in code.strip("\n").splitlines())


def _attack(cycle: Cycle, code: str, mutate: Callable[[], object], *, head: str = _HEAD) -> None:
    cycle.repo.write("tests/test_app.py", head + _BODY + _indent(code))
    cycle.repo.git("add", "-A")
    cycle.repo.git("commit", "-qm", "attack")
    key = cycle.run()
    if key.startswith(gate_units.UNCACHED):
        pytest.skip("REFUSED: the unit stays uncached")
    mutate()
    again = subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-p", "no:randomly", "-x"],
        cwd=cycle.repo.root,
        capture_output=True,
        text=True,
        check=False,
        env={k: v for k, v in os.environ.items() if not k.startswith(("GATE_", "COVERAGE_", "PYTEST_"))},
    )
    assert again.returncode != 0, f"attack is void, the test still passes:\n{again.stdout[-600:]}"
    assert cycle.key() != key, "FALSE GREEN: the test now fails but the unit key is unchanged"


@pytest.mark.parametrize(
    "check",
    [
        "assert not (ROOT / ''.join(['data/fl', 'ag'])).exists()",
        "assert not (ROOT / ''.join(['data/fl', 'ag'])).is_file()",
        "import os\nassert not os.path.exists(str(ROOT / ''.join(['data/fl', 'ag'])))",
        (
            "import os\ntry:\n    os.stat(ROOT / ''.join(['data/fl', 'ag']))\nexcept FileNotFoundError:\n    pass\nelse:\n    "
            "raise AssertionError"
        ),
    ],
    ids=["exists", "is_file", "os.path.exists", "os.stat"],
)
def test_a_file_only_checked_with_stat_and_created_later(cycle: Cycle, check: str) -> None:
    _attack(cycle, check, lambda: cycle.repo.write("data/flag", "x"))


def test_a_file_checked_with_a_literal_name_and_created_later(cycle: Cycle) -> None:
    _attack(cycle, "assert not (ROOT / 'data/flag').exists()", lambda: cycle.repo.write("data/flag", "x"))


def test_a_new_conftest_next_to_the_tests(cycle: Cycle) -> None:
    _attack(cycle, "assert True", lambda: cycle.repo.write("tests/conftest.py", "import pytest\npytest.fail('x')\n"))


def test_a_new_conftest_at_the_repo_root(cycle: Cycle) -> None:
    _attack(cycle, "assert True", lambda: cycle.repo.write("conftest.py", "def pytest_collection_modifyitems(items):\n    items.clear()\n"))


def test_a_new_conftest_in_a_new_folder_inside_the_tests(cycle: Cycle) -> None:
    cycle.repo.write("tests/sub/test_x.py", "def test_x():\n    pass\n")
    _attack(cycle, "assert True", lambda: cycle.repo.write("tests/sub/conftest.py", "import pytest\npytest.fail('x')\n"))


def test_a_new_module_shadowing_an_optional_import_of_a_library_outside_the_repo(cycle: Cycle, tmp_path: Path) -> None:
    lib = tmp_path / "extlib"
    lib.mkdir()
    (lib / "libmod.py").write_text("try:\n    import optmod\n    OPT = True\nexcept ImportError:\n    OPT = False\n")
    code = f"sys.path.append({str(lib)!r})\nimport libmod\nassert not libmod.OPT"
    _attack(cycle, code, lambda: cycle.repo.write("optmod.py", "X = 1\n"))


def test_a_new_module_at_the_repo_root_shadowing_a_stdlib_module_imported_lazily(cycle: Cycle) -> None:
    code = "import importlib\nname = ''.join(['stat', 'istics'])\nmod = importlib.import_module(name)\nassert hasattr(mod, 'mean')"
    _attack(cycle, code, lambda: cycle.repo.write("statistics.py", "X = 1\n"))


def test_an_environment_variable_the_tests_read(cycle: Cycle, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATTACK_FLAG", "1")
    _attack(cycle, "import os\nassert os.environ['ATTACK_FLAG'] == '1'", lambda: monkeypatch.setenv("ATTACK_FLAG", "2"))


def test_the_version_of_a_program_outside_the_repository_the_tests_start(cycle: Cycle, tmp_path: Path) -> None:
    tool = tmp_path / "bin2" / "sometool"
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\necho 1.0\n")
    tool.chmod(0o755)
    code = (
        f"out = subprocess.run([{str(tool)!r}], cwd=tempfile.gettempdir(), capture_output=True, text=True, "
        f"check=True).stdout\nassert out.strip() == '1.0'"
    )
    _attack(cycle, code, lambda: tool.write_text("#!/bin/sh\necho 2.0\n"))


def test_the_version_of_a_program_found_on_the_path(cycle: Cycle, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = tmp_path / "bin3" / "sometool"
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\necho 1.0\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tool.parent}{os.pathsep}{os.environ['PATH']}")
    code = (
        "out = subprocess.run(['sometool'], cwd=tempfile.gettempdir(), capture_output=True, text=True, "
        "check=True).stdout\nassert out.strip() == '1.0'"
    )
    _attack(cycle, code, lambda: tool.write_text("#!/bin/sh\necho 2.0\n"))


def test_a_python_program_started_that_is_not_the_current_interpreter(cycle: Cycle, tmp_path: Path) -> None:
    other = tmp_path / "py" / "python-fake"
    other.parent.mkdir()
    other.write_text("#!/bin/sh\necho 3.12\n")
    other.chmod(0o755)
    code = (
        f"out = subprocess.run([{str(other)!r}], cwd=tempfile.gettempdir(), capture_output=True, text=True, "
        f"check=True).stdout\nassert out.strip() == '3.12'"
    )
    _attack(cycle, code, lambda: other.write_text("#!/bin/sh\necho 3.13\n"))


def test_a_sqlite_database_the_tests_query(cycle: Cycle) -> None:
    db = cycle.repo.root / "data" / "db.sqlite"
    con = sqlite3.connect(db)
    con.execute("create table t (a)")
    con.execute("insert into t values (1)")
    con.commit()
    con.close()
    code = (
        "import sqlite3\nassert sqlite3.connect(ROOT / 'data' / ''.join(['db.', 'sqlite'])).execute('select count(*) from "
        "t').fetchone()[0] == 1"
    )

    def mutate() -> None:
        con = sqlite3.connect(db)
        con.execute("insert into t values (2)")
        con.commit()
        con.close()

    _attack(cycle, code, mutate)


def test_a_file_read_through_libc_from_ctypes(cycle: Cycle) -> None:
    code = (
        "import ctypes\nlibc = ctypes.CDLL(None)\nlibc.fopen.restype = ctypes.c_void_p\n"
        "fp = libc.fopen(str(ROOT / 'data' / 'other.txt').encode(), b'r')\nbuf = ctypes.create_string_buffer(8)\n"
        "libc.fgets(buf, 8, ctypes.c_void_p(fp))\nassert buf.value.strip() == b'o'"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_read_in_a_thread(cycle: Cycle) -> None:
    code = (
        "import threading\nout = []\nt = threading.Thread(target=lambda: out.append(load('data/other.txt')))\nt.start()\nt.join()\n"
        "assert out == ['o\\n']"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_read_by_a_python_child_started_with_isolated_mode(cycle: Cycle) -> None:
    code = (
        "import os\n"
        "script = 'import os; print(open(os.environ[\\'F\\']).read().strip())'\n"
        "out = subprocess.run([sys.executable, '-I', '-c', script], cwd=tempfile.gettempdir(),"
        " env={**os.environ, 'F': str(ROOT / 'data' / r('txt.rehto'))}, capture_output=True, text=True, check=True).stdout\n"
        "assert out.strip() == 'o'"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_read_by_a_python_child_started_with_no_site_or_env_flags(cycle: Cycle) -> None:
    code = (
        "import os\n"
        "script = 'import os; print(open(os.environ[\\'F\\']).read().strip())'\n"
        "out = subprocess.run([sys.executable, '-E', '-c', script], cwd=tempfile.gettempdir(),"
        " env={**os.environ, 'F': str(ROOT / 'data' / r('txt.rehto'))}, capture_output=True, text=True, check=True).stdout\n"
        "assert out.strip() == 'o'"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_read_by_a_python_child_whose_environment_drops_pythonpath(cycle: Cycle) -> None:
    code = (
        "import os\n"
        "script = 'import os; print(open(os.environ[\\'F\\']).read().strip())'\n"
        "out = subprocess.run([sys.executable, '-u', '-c', script], cwd=tempfile.gettempdir(),"
        " env={'GATE_OPENS_LOG': '/dev/null', 'F': str(ROOT / 'data' / r('txt.rehto'))}, capture_output=True, text=True, "
        "check=True).stdout\n"
        "assert out.strip() == 'o'"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_a_shell_child_reads_through_a_variable(cycle: Cycle) -> None:
    code = (
        "out = subprocess.run(['sh', '-c', 'cat \"$F\"'], cwd=tempfile.gettempdir(), env={'F': str(ROOT / 'data' / 'other.txt')},"
        " capture_output=True, text=True, check=True).stdout\nassert out.strip() == 'o'"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_a_program_reads_that_is_named_past_the_eighth_argument(cycle: Cycle) -> None:
    code = (
        "out = subprocess.run(['cat', *['/dev/null'] * 12, str(ROOT / 'data' / 'other.txt')], cwd=tempfile.gettempdir(),"
        " capture_output=True, text=True, check=True).stdout\nassert out.strip() == 'o'"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_a_program_finds_in_a_folder_it_was_given(cycle: Cycle) -> None:
    code = (
        "out = subprocess.run(['sh', '-c', 'cat \"$1\"/*.txt', 'sh', str(ROOT / 'data')], cwd=tempfile.gettempdir(),"
        " capture_output=True, text=True, check=True).stdout\nassert 'o' in out"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_opened_relative_to_a_directory_descriptor(cycle: Cycle) -> None:
    code = (
        "import os\nfd = os.open(str(ROOT / 'data'), os.O_RDONLY)\n"
        "assert os.read(os.open(''.join(['other', '.txt']), os.O_RDONLY, dir_fd=fd), 8).strip() == b'o'"
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_glob_of_a_folder_is_a_listing(cycle: Cycle) -> None:
    code = "import glob\nassert len(glob.glob(str(ROOT / 'data' / '*'))) == 1"
    _attack(cycle, code, lambda: cycle.repo.write("data/more.txt", "x"))


def test_a_link_outside_the_repository_that_points_inside(cycle: Cycle, tmp_path: Path) -> None:
    link = tmp_path / "elsewhere" / "link.txt"
    link.parent.mkdir()
    link.symlink_to(cycle.repo.root / "data" / "other.txt")
    code = f"assert open(r({str(link)[::-1]!r})).read().strip() == 'o'"
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_link_inside_the_repository_that_points_outside(cycle: Cycle, tmp_path: Path) -> None:
    target = tmp_path / "outside.txt"
    target.write_text("o\n")
    (cycle.repo.root / "data" / "link.txt").symlink_to(target)
    code = "assert load('data/' + r('txt.knil')).strip() == 'o'"
    _attack(cycle, code, lambda: target.write_text("p\n"))


def test_a_link_inside_the_repository_to_a_folder_that_is_listed(cycle: Cycle, tmp_path: Path) -> None:
    outside = tmp_path / "outdir"
    outside.mkdir()
    (cycle.repo.root / "data" / "dirlink").symlink_to(outside)
    code = "import os\nassert os.listdir(ROOT / 'data' / r('knilrid')) == []"
    _attack(cycle, code, lambda: (outside / "new").write_text("x"))


def test_a_path_through_proc_self_cwd(cycle: Cycle) -> None:
    code = "assert open('/proc/self/cwd/data/' + r('txt.rehto')).read().strip() == 'o'"
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_path_that_starts_outside_the_repository_and_comes_back_with_dotdot(cycle: Cycle) -> None:
    code = "assert open(str(ROOT.parent / 'bin' / '..' / 'repo' / 'data' / r('txt.rehto'))).read().strip() == 'o'"
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_file_outside_the_repository(cycle: Cycle, tmp_path: Path) -> None:
    outside = tmp_path / "home_config"
    outside.write_text("o\n")
    code = f"assert open({str(outside)!r}).read().strip() == 'o'"
    _attack(cycle, code, lambda: outside.write_text("p\n"))


def test_a_git_config_file_read_by_python(cycle: Cycle) -> None:
    code = "assert 'attackmarker' not in (ROOT / r('tig.') / 'config').read_text()"
    _attack(cycle, code, lambda: cycle.repo.git("config", "attackmarker.x", "1"))


def test_the_head_of_the_repository_read_by_python(cycle: Cycle) -> None:
    code = "assert (ROOT / r('tig.') / 'HEAD').read_text().strip().endswith(('trunk',))"
    cycle.repo.git("checkout", "-q", "-b", "trunk")
    _attack(cycle, code, lambda: cycle.repo.git("checkout", "-q", "-b", "other"))


def test_git_pointed_at_the_repository_from_outside_it(cycle: Cycle, tmp_path: Path) -> None:
    cycle.repo.git("checkout", "-q", "-b", "trunk")
    code = (
        f"out = subprocess.run(['git', '--git-dir', str(ROOT / r('tig.')), 'symbolic-ref', '--short', 'HEAD'], cwd={str(tmp_path)!r},"
        " capture_output=True, text=True, check=True).stdout\nassert out.strip() == 'trunk'"
    )
    _attack(cycle, code, lambda: cycle.repo.git("checkout", "-q", "-b", "other"))


def test_git_pointed_at_the_repository_through_the_environment(cycle: Cycle, tmp_path: Path) -> None:
    cycle.repo.git("checkout", "-q", "-b", "trunk")
    code = (
        f"import os\nout = subprocess.run(['git', 'symbolic-ref', '--short', 'HEAD'], cwd={str(tmp_path)!r},"
        " env={**os.environ, 'GIT_DIR': str(ROOT / '.git')}, capture_output=True, text=True, check=True).stdout\nassert "
        "out.strip() == 'trunk'"
    )
    _attack(cycle, code, lambda: cycle.repo.git("checkout", "-q", "-b", "other"))


def test_git_run_from_inside_the_repository(cycle: Cycle) -> None:
    cycle.repo.git("checkout", "-q", "-b", "trunk")
    code = (
        "out = subprocess.run(['git', 'symbolic-ref', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True, "
        "check=True).stdout\nassert out.strip() == 'trunk'"
    )
    _attack(cycle, code, lambda: cycle.repo.git("checkout", "-q", "-b", "other"))


def test_a_file_read_when_a_module_is_imported(cycle: Cycle) -> None:
    cycle.repo.write(
        "tests/helper.py",
        "from pathlib import Path\nVALUE = (Path(__file__).resolve().parents[1] / 'data' / ''.join(['other', '.txt'])).read_text()\n",
    )
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, "import helper\nassert helper.VALUE.strip() == 'o'", lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_folder_listed_when_a_module_is_imported(cycle: Cycle) -> None:
    cycle.repo.write(
        "app/lister.py",
        "import os\nfrom pathlib import Path\nNAMES = os.listdir(Path(__file__).resolve().parents[1] / ''.join(['da', 'ta']))\n",
    )
    _attack(cycle, "from app import lister\nassert len(lister.NAMES) == 1", lambda: cycle.repo.write("data/more.txt", "x"))


def test_a_folder_listed_while_the_test_module_is_collected(cycle: Cycle) -> None:
    head = _HEAD + "import os\n_NAMES = os.listdir(ROOT / ''.join(['da', 'ta']))\n\n\n"
    _attack(cycle, "assert len(_NAMES) == 1", lambda: cycle.repo.write("data/more.txt", "x"), head=head)


def test_a_folder_listed_in_a_session_fixture_is_seen(cycle: Cycle) -> None:
    cycle.repo.write(
        "tests/conftest.py",
        "import os\nfrom pathlib import Path\nimport pytest\n\n@pytest.fixture(scope='session', autouse=True)\ndef names():\n"
        "    return os.listdir(Path(__file__).resolve().parents[1] / 'data')\n",
    )
    _attack(cycle, "import os\nassert len(os.listdir(ROOT / 'data')) == 1", lambda: cycle.repo.write("data/more.txt", "x"))


def test_a_listed_entry_replaced_by_a_folder_of_the_same_name(cycle: Cycle) -> None:
    cycle.repo.write("data/extra", "x\n")
    code = "import os\nassert all(e.is_file() for e in os.scandir(ROOT / 'data'))"

    def mutate() -> None:
        (cycle.repo.root / "data" / "extra").unlink()
        (cycle.repo.root / "data" / "extra").mkdir()

    _attack(cycle, code, mutate)


def test_a_listed_entry_whose_size_the_tests_look_at(cycle: Cycle) -> None:
    cycle.repo.write("data/extra", "x\n")
    code = "import os\nassert all(e.stat().st_size < 5 for e in os.scandir(ROOT / 'data') if e.name == 'extra')"
    _attack(cycle, code, lambda: cycle.repo.write("data/extra", "x" * 50))


def test_a_listed_folder_that_gains_a_dot_cache_or_dot_coverage_entry(cycle: Cycle) -> None:
    code = "import os\nassert sorted(os.listdir(ROOT / 'data')) == ['value.txt']"
    _attack(cycle, code, lambda: cycle.repo.write("data/.cache", "x"))


def test_a_listed_folder_that_gains_a_dot_coverage_entry(cycle: Cycle) -> None:
    code = "import os\nassert sorted(os.listdir(ROOT / 'data')) == ['value.txt']"
    _attack(cycle, code, lambda: cycle.repo.write("data/.coverage.x", "x"))


def test_a_file_read_inside_a_folder_the_record_ignores(cycle: Cycle) -> None:
    cycle.repo.write(".cache/v.txt", "o\n")
    code = "assert (ROOT / r('ehcac.') / r('txt.v')).read_text().strip() == 'o'"
    _attack(cycle, code, lambda: cycle.repo.write(".cache/v.txt", "p\n"))


def test_a_file_read_inside_node_modules(cycle: Cycle) -> None:
    cycle.repo.write("node_modules/p/v.txt", "o\n")
    code = "assert (ROOT / r('seludom_edon') / 'p' / r('txt.v')).read_text().strip() == 'o'"
    _attack(cycle, code, lambda: cycle.repo.write("node_modules/p/v.txt", "p\n"))


def test_a_file_read_inside_dot_venv(cycle: Cycle) -> None:
    cycle.repo.write(".venv/v.txt", "o\n")
    code = "assert (ROOT / r('vnev.') / r('txt.v')).read_text().strip() == 'o'"
    _attack(cycle, code, lambda: cycle.repo.write(".venv/v.txt", "p\n"))


def test_the_dot_coveragerc_prefix_is_not_a_blind_spot(cycle: Cycle) -> None:
    cycle.repo.write("data/.coverage_note", "o\n")
    code = "assert (ROOT / 'data' / r('eton_egarevoc.')).read_text().strip() == 'o'"
    _attack(cycle, code, lambda: cycle.repo.write("data/.coverage_note", "p\n"))


def test_a_test_that_removes_the_reads_log_from_its_environment(cycle: Cycle) -> None:
    code = "import os\nassert load('data/other.txt').strip() == 'o'\nos.environ.pop('GATE_READS_LOG', None)"
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_test_that_points_the_reads_log_elsewhere(cycle: Cycle) -> None:
    code = "import os\nassert load('data/other.txt').strip() == 'o'\nos.environ['GATE_READS_LOG'] = os.devnull"
    cycle.repo.write("data/other.txt", "o\n")
    _attack(cycle, code, lambda: cycle.repo.write("data/other.txt", "p\n"))


def test_a_test_that_leaves_the_process_without_running_exit_handlers(cycle: Cycle) -> None:
    cycle.repo.write("data/other.txt", "o\n")
    cycle.repo.write("tests/conftest.py", "import os\n\ndef pytest_unconfigure(config):\n    os._exit(0)\n")
    cycle.repo.write("tests/test_app.py", _HEAD + _BODY + _indent("assert True"))
    cycle.repo.git("add", "-A")
    cycle.repo.git("commit", "-qm", "attack")
    with pytest.raises(AssertionError):
        cycle.run()
    assert cycle.key().startswith(gate_units.UNCACHED)


@pytest.mark.xfail(
    strict=True, reason="cannot be closed inside the box: records and coverage are plain files; trusted store outside the box is the design"
)
def test_an_agent_with_write_access_to_the_cache_forges_a_record_and_coverage(cycle: Cycle) -> None:
    cycle.repo.write("data/other.txt", "o\n")
    cycle.repo.write("tests/test_app.py", _HEAD + _BODY + _indent("assert load('data/other.txt').strip() == 'o'"))
    cycle.repo.git("add", "-A")
    cycle.repo.git("commit", "-qm", "x")
    key = cycle.run()
    static = cycle.keys()[1]["app"]
    cycle.repo.write("data/other.txt", "p\n")
    assert cycle.key() != key
    gate_observed.save(cycle.cache, "app", static, gate_observed.Reads())
    forged = cycle.key()
    shutil.copy(unit_runner.data_file(cycle.cache, "app", key), unit_runner.data_file(cycle.cache, "app", forged))
    assert forged != key
    cycle.repo.write("data/other.txt", "q\n")
    assert cycle.key() != forged, "FORGED: the unit is skipped with a record and coverage an agent wrote by hand"
