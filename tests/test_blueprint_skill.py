"""The blueprint skill's own contract: an owner row is decided per row, never by a blanket yes.

shelf-fkx: provisional recipes applied on a blanket yes broke lifesim clones (shelf-o5a) and
packages (shelf-ir7), so the skill's remediate step must ask for each owner row's own decision.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

_SKILL = Path(__file__).resolve().parents[1] / "skills" / "blueprint" / "SKILL.md"


def _section(text: str, heading: str) -> str:
    start = text.index(f"## {heading}")
    return text[start : text.index("\n## ", start)]


def test_the_remediate_step_asks_per_owner_row_and_rejects_a_blanket_yes_for_them() -> None:
    step = _section(_SKILL.read_text(), "3. Remediate")
    intro = next(line for line in step.splitlines() if "one yes" in line)
    rest = step[step.index("- `owner` rows:") :]
    owner = rest[: rest.index("\n- ") if "\n- " in rest else len(rest)]
    # the blanket yes names what it covers, and the owner's rows are outside it
    assert "one yes covers the `auto` and `agent` rows" in intro
    assert "never the `owner` rows" in intro
    # each owner row is its own decision; grouped reading never merges the decisions
    assert "one decision per row" in owner
    assert "blanket yes never applies an owner row" in owner
    assert "unproven-standard" in owner


_LAUNCHER = _SKILL.parent / "trust-first"
_MISE = """#!/bin/sh
case "$1" in
    trust) if [ -f "$STUB_TRUSTED" ]; then echo "$PWD/.config/mise.toml: trusted"; else echo "$PWD/.config/mise.toml: untrusted"; fi ;;
    *) echo "mise ERROR not trusted" >&2; exit 1 ;;
esac
"""
_ENGINE = '#!/bin/sh\necho "engine ran: $*"\n'


def _clone(tmp_path: Path, *, trusted: bool) -> tuple[Path, dict[str, str]]:
    """A git repo with a mise config; `mise` and `engine` are stubs on PATH (a real shim dies on an untrusted config before python)."""
    repo = tmp_path / "clone"
    (repo / ".config").mkdir(parents=True)
    (repo / ".config" / "mise.toml").write_text("[tools]\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("mise", _MISE), ("engine", _ENGINE)):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    trust_flag = tmp_path / "trusted"
    if trusted:
        trust_flag.touch()
    host = ":".join(sorted({str(Path(found).parent) for found in map(shutil.which, ("sh", "git", "grep", "head")) if found}))
    env = {"PATH": f"{bin_dir}:{host}", "STUB_TRUSTED": str(trust_flag), "HOME": str(tmp_path)}
    return repo, env


def _launch(cwd: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["/bin/sh", str(_LAUNCHER), *args], cwd=cwd, env=env, capture_output=True, text=True, check=False)


def test_inside_an_untrusted_clone_the_first_output_is_the_one_line_diagnosis(tmp_path: Path) -> None:
    """shelf-nbmm.163: `uv run blueprint` inside an untrusted clone died in the uv shim, so blueprint's own diagnosis never ran."""
    repo, env = _clone(tmp_path, trusted=False)
    done = _launch(repo, env, "engine", "--repo", ".")
    config = f"{repo.resolve()}/.config/mise.toml"
    assert done.returncode == 3
    assert done.stdout == ""
    assert done.stderr == (
        f"blueprint: mise config {config} is untrusted, so every mise shim (uv, just, bd) refuses here; "
        f"read it, then run: mise trust --yes {config}\n"
    )


def test_the_repo_flag_names_the_clone_wherever_the_command_runs_from(tmp_path: Path) -> None:
    repo, env = _clone(tmp_path, trusted=False)
    done = _launch(tmp_path, env, "engine", f"--repo={repo}")
    assert done.returncode == 3
    assert "mise trust --yes" in done.stderr


def test_a_trusted_clone_runs_the_command_untouched(tmp_path: Path) -> None:
    repo, env = _clone(tmp_path, trusted=True)
    done = _launch(repo, env, "engine", "--repo", ".", "apply")
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == "engine ran: --repo . apply\n"


def test_a_repo_without_mise_runs_the_command(tmp_path: Path) -> None:
    repo, env = _clone(tmp_path, trusted=False)
    (repo / ".config" / "mise.toml").unlink()
    assert _launch(repo, env, "engine").returncode == 0


def test_mise_reports_the_folder_and_the_launcher_names_the_config_file_to_trust(tmp_path: Path) -> None:
    """shelf-nbmm.166: the real `mise trust --show` lists the folder (home abbreviated as ~); the line must name the file."""
    repo, env = _clone(tmp_path, trusted=False)
    env["HOME"] = str(tmp_path.resolve())
    (repo / "mise.toml").write_text("[tools]\n")
    shown = f"~/{repo.name}: untrusted"
    (tmp_path / "bin" / "mise").write_text(f'#!/bin/sh\ncase "$1" in\n    trust) echo "{shown}" ;;\n    *) exit 1 ;;\nesac\n')
    done = _launch(repo, env, "engine")
    base = repo.resolve()
    assert done.returncode == 3
    assert done.stderr == (
        f"blueprint: mise config {base}/.config/mise.toml, {base}/mise.toml is untrusted, so every mise shim (uv, just, bd) refuses "
        f"here; read it, then run: mise trust --yes {base}/.config/mise.toml; mise trust --yes {base}/mise.toml\n"
    )
