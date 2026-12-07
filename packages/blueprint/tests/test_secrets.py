"""Secrets: a sealed file really is sealed, and a sops rule covers it."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.secrets.sops_tree import plain_yaml
from blueprint.model import Verdict
from blueprint.runner import run
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo

_SEALED = (
    "TOKEN=ENC[AES256_GCM,data:abc,iv:def,tag:ghi,type:str]\n"
    "sops_age__list_0__map_recipient=age1xyz\n"
    "sops_mac=ENC[AES256_GCM,data:mac,iv:x,tag:y,type:str]\n"
    "sops_version=3.13.3\n"
)
_RULES = "creation_rules:\n  - path_regex: hosts/[^/]+/stacks/.*\\.sops$\n    age: age1xyz\n"


def _rows(repo: Repo) -> dict[str, tuple[Verdict, str]]:
    repo.commit()
    return {r.id: (r.verdict, r.evidence) for r in run(repo.root, concern="secrets", env=repo.env).rows}


def _sops_repo(repo: Repo) -> None:
    repo.write(".sops.yaml", _RULES)
    repo.write("hosts/bee/stacks/web.secrets.env.sops", _SEALED)


def test_a_sealed_and_covered_repo_passes(repo: Repo) -> None:
    _sops_repo(repo)
    rows = _rows(repo)
    assert {rows[i][0] for i in ("secrets.encrypted", "secrets.rule-coverage")} == {Verdict.PASSING}


def test_a_repo_without_sops_is_not_applicable(repo: Repo) -> None:
    repo.write("README.md", "x\n")
    rows = _rows(repo)
    assert rows["secrets.encrypted"][0] is Verdict.NOT_APPLICABLE
    assert rows["secrets.rule-coverage"][0] is Verdict.NOT_APPLICABLE


def test_a_plaintext_file_under_a_sops_name_fails(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write("hosts/bee/stacks/db.secrets.env.sops", "PASSWORD=hunter2\n")
    verdict, evidence = _rows(repo)["secrets.encrypted"]
    assert verdict is Verdict.FAILING
    assert "db.secrets.env.sops" in evidence
    assert "web.secrets.env.sops" not in evidence


def test_one_plaintext_line_in_a_sealed_file_fails(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write("hosts/bee/stacks/web.secrets.env.sops", _SEALED + "DEBUG_TOKEN=plain\n")
    assert _rows(repo)["secrets.encrypted"][0] is Verdict.FAILING


def test_a_sealed_yaml_file_passes(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write(".sops.yaml", _RULES + "  - path_regex: \\.sops\\.yaml$\n    age: age1xyz\n")
    repo.write("conf/app.sops.yaml", "key: ENC[AES256_GCM,data:a,iv:b,tag:c,type:str]\nsops:\n    mac: ENC[AES256_GCM,data:m]\n")
    assert _rows(repo)["secrets.encrypted"][0] is Verdict.PASSING


def test_the_rules_file_is_not_taken_for_a_secret(repo: Repo) -> None:
    _sops_repo(repo)
    evidence = _rows(repo)["secrets.encrypted"][1]
    assert ".sops.yaml" not in evidence
    assert "1 sops file" in evidence


def test_a_file_no_rule_covers_fails(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write("other/new.secrets.env.sops", _SEALED)
    verdict, evidence = _rows(repo)["secrets.rule-coverage"]
    assert verdict is Verdict.FAILING
    assert "other/new.secrets.env.sops" in evidence


def test_sops_files_without_rules_are_not_set_up(repo: Repo) -> None:
    _sops_repo(repo)
    (repo.root / ".sops.yaml").unlink()
    assert _rows(repo)["secrets.rule-coverage"][0] is Verdict.NOT_SET_UP


_PIN = '[tools]\ngitleaks = "8.30.1"\n'
_HOOK = "repos:\n- repo: local\n  hooks:\n  - id: secrets\n    entry: uv run python -m blueprint.secret_scan staged\n    language: system\n"


def test_a_pinned_scanner_the_hooks_run_passes(repo: Repo) -> None:
    repo.write("mise.toml", _PIN)
    repo.write(".pre-commit-config.yaml", _HOOK)
    assert _rows(repo)["secrets.scanner"][0] is Verdict.PASSING


def test_a_pinned_scanner_the_gate_runs_passes(repo: Repo) -> None:
    repo.write("mise.toml", '[tools]\n"aqua:gitleaks/gitleaks" = "8.30.1"\n')
    repo.write("justfile", "secrets:\n    uv run python -m blueprint.secret_scan range\n")
    assert _rows(repo)["secrets.scanner"][0] is Verdict.PASSING


def test_a_repo_with_no_scanner_pin_fails(repo: Repo) -> None:
    repo.write(".pre-commit-config.yaml", _HOOK)
    verdict, evidence = _rows(repo)["secrets.scanner"]
    assert verdict is Verdict.FAILING
    assert "pin" in evidence


def test_a_pinned_scanner_nothing_runs_fails(repo: Repo) -> None:
    repo.write("mise.toml", _PIN)
    repo.write("justfile", "check:\n    echo ok\n")
    verdict, evidence = _rows(repo)["secrets.scanner"]
    assert verdict is Verdict.FAILING
    assert "runs" in evidence


def test_a_full_history_scan_in_a_commit_hook_fails(repo: Repo) -> None:
    repo.write("mise.toml", _PIN)
    repo.write(".pre-commit-config.yaml", _HOOK.replace("secret_scan staged", "secret_scan full"))
    verdict, evidence = _rows(repo)["secrets.scanner"]
    assert verdict is Verdict.FAILING
    assert "full" in evidence


def test_a_full_scan_recipe_for_the_release_gate_is_fine(repo: Repo) -> None:
    repo.write("mise.toml", _PIN)
    repo.write(
        "justfile",
        "secrets:\n    uv run python -m blueprint.secret_scan range\nsecrets-all:\n    uv run python -m blueprint.secret_scan full\n",
    )
    assert _rows(repo)["secrets.scanner"][0] is Verdict.PASSING


def test_a_plaintext_value_beside_encrypted_ones_in_a_yaml_file_fails(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write(".sops.yaml", _RULES + "  - path_regex: \\.sops\\.yaml$\n    age: age1xyz\n")
    repo.write(
        "conf/app.sops.yaml",
        "key: ENC[AES256_GCM,data:a,iv:b,tag:c,type:str]\ndb:\n    password: hunter2\nsops:\n    mac: ENC[AES256_GCM,data:m]\n",
    )
    verdict, evidence = _rows(repo)["secrets.encrypted"]
    assert verdict is Verdict.FAILING
    assert "conf/app.sops.yaml" in evidence


def test_a_plaintext_value_in_a_json_file_fails(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write(".sops.yaml", _RULES + "  - path_regex: \\.sops\\.json$\n    age: age1xyz\n")
    repo.write(
        "conf/app.sops.json",
        '{"key": "ENC[AES256_GCM,data:a,iv:b,tag:c,type:str]", "port": 5432, "sops": {"mac": "ENC[AES256_GCM,data:m]"}}\n',
    )
    assert _rows(repo)["secrets.encrypted"][0] is Verdict.FAILING


def test_a_key_sops_leaves_plain_by_its_suffix_passes(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write(".sops.yaml", _RULES + "  - path_regex: \\.sops\\.yaml$\n    age: age1xyz\n")
    repo.write(
        "conf/app.sops.yaml",
        "key: ENC[AES256_GCM,data:a,iv:b,tag:c,type:str]\n"
        "list:\n    - ENC[AES256_GCM,data:x,iv:b,tag:c,type:int]\n"
        "host_unencrypted: db.local\nempty: {}\n"
        "sops:\n    age:\n        - recipient: age1xyz\n    mac: ENC[AES256_GCM,data:m]\n    unencrypted_suffix: _unencrypted\n",
    )
    assert _rows(repo)["secrets.encrypted"][0] is Verdict.PASSING


def test_only_the_keys_an_encrypted_regex_names_must_be_sealed(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write(".sops.yaml", _RULES + "  - path_regex: \\.sops\\.yaml$\n    age: age1xyz\n")
    body = "kind: Secret\ndata:\n    token: {token}\nsops:\n    mac: ENC[AES256_GCM,data:m]\n    encrypted_regex: ^(data|stringData)$\n"
    repo.write("conf/app.sops.yaml", body.format(token="ENC[AES256_GCM,data:a,iv:b,tag:c,type:str]"))
    assert _rows(repo)["secrets.encrypted"][0] is Verdict.PASSING
    repo.write("conf/app.sops.yaml", body.format(token="hunter2"))
    assert _rows(repo)["secrets.encrypted"][0] is Verdict.FAILING


def test_a_dotenv_key_named_like_sops_metadata_is_still_read(repo: Repo) -> None:
    _sops_repo(repo)
    repo.write("hosts/bee/stacks/web.secrets.env.sops", _SEALED + "sops_token=hunter2\n")
    assert _rows(repo)["secrets.encrypted"][0] is Verdict.FAILING


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("justfile", "check:\n    echo ok\n# TODO: run gitleaks here\n"),
        (
            ".pre-commit-config.yaml",
            _HOOK.replace("python -m blueprint.secret_scan staged", "gitleaks git --staged") + "    stages: [manual]\n",
        ),
    ],
)
def test_a_scanner_named_only_in_a_comment_or_a_manual_hook_runs_nothing(repo: Repo, name: str, text: str) -> None:
    repo.write("mise.toml", _PIN)
    repo.write(name, text)
    assert _rows(repo)["secrets.scanner"][0] is Verdict.FAILING


_REAL = Path(__file__).parent / "fixtures" / "sops"


@pytest.mark.parametrize("name", sorted(p.name for p in _REAL.iterdir()))
def test_files_sops_itself_sealed_pass(repo: Repo, name: str) -> None:
    # Real sops 3.13.3 output (throwaway age key): empty strings and nulls stay plain, a key may hold `:`, lists nest.
    # Kept under names that are no sops name, so the shelf's own audit does not take them for its secrets.
    stem, ext = name.rsplit(".", 1)
    repo.write(".sops.yaml", "creation_rules:\n  - path_regex: \\.sops\n    age: age1xyz\n")
    repo.write(f"conf/{stem}.{ext}.sops" if ext == "env" else f"conf/{stem}.sops.{ext}", (_REAL / name).read_text())
    assert _rows(repo)["secrets.encrypted"] == (Verdict.PASSING, "1 sops file, every value ENC[...] with a MAC")


@pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
def test_a_scanner_the_imported_gate_steps_through_passes(repo: Repo) -> None:
    # The rendered gate: `check` hands `secrets` to `steps` from an imported part; the row read only the justfile and failed it.
    repo.write("mise.toml", _PIN)
    repo.write("justfile", "import 'gate.just'\n")
    repo.write(
        "gate.just",
        "check: (steps 'secrets')\n\nsteps +names:\n    echo {{ names }}\n\nsecrets:\n    uv run python -m blueprint.secret_scan range\n",
    )
    assert _rows(repo)["secrets.scanner"][0] is Verdict.PASSING


_ENC_VALUE = "ENC[AES256_GCM,data:a,iv:b,tag:c,type:str]"


@given(st.lists(st.sampled_from(["k: v", "k:", "  - x", "- - y", "  n: 1", "# c", "", "sops:", "    mac: m", "a: |", "  t"]), max_size=40))
def test_the_yaml_reader_answers_every_shape_and_names_only_plain_values(lines: list[str]) -> None:
    text = "\n".join(lines)
    assert all(isinstance(name, str) for name in plain_yaml(text))
    sealed = "\n".join(ln.replace(": v", f": {_ENC_VALUE}").replace("- x", f"- {_ENC_VALUE}") for ln in lines if "|" not in ln)
    assert not [n for n in plain_yaml(sealed) if "ENC[" in n]
