from __future__ import annotations

import json
import posixpath
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from blueprint import config, gate_member, gate_py, gate_units, release_coverage, toolchain, unit_runner
from blueprint.config import tool as blueprint_tool
from blueprint.model import without_git_location
from blueprint.projects import python_members
from blueprint.scratch_root import scratch_root

DEFAULT_PYTEST_ARGS = "-p no:cov"
_TAKES_A_VALUE = frozenset(
    {
        "-k",
        "-m",
        "-p",
        "-c",
        "-o",
        "-W",
        "-n",
        "-r",
        "--rootdir",
        "--confcutdir",
        "--basetemp",
        "--ignore",
        "--ignore-glob",
        "--deselect",
        "--junitxml",
        "--durations",
        "--durations-min",
        "--maxfail",
        "--tb",
        "--dist",
        "--import-mode",
        "--log-level",
        "--cov",
        "--cov-report",
        "--cov-config",
        "--timeout",
        "--seed",
        "--capture",
        "--color",
    }
)

Execute = Callable[..., tuple[int, str]]


def whole_suite_plan() -> str:
    return "tests\t\n"


def is_workspace(repo: Path) -> bool:
    return bool(python_members(repo))


def shared_git_dir(repo: Path) -> Path:
    done = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=repo, capture_output=True, text=True, check=False, timeout=60)
    shared = Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else Path(".git")
    return shared if shared.is_absolute() else repo / shared


def cache_dir(repo: Path) -> Path:
    return unit_runner.worktree_cache(shared_git_dir(repo) / "gate-coverage", repo)


def _release_cache(repo: Path, chain: str, floor: float | None, env: dict[str, str]) -> release_coverage.ReleaseCoverage | None:
    if re.fullmatch(r"blueprint-v[0-9]+\.[0-9]+\.[0-9]+", chain) is None:
        msg = f"invalid release chain: {chain}"
        raise ValueError(msg)
    head = release_coverage.clean_head(repo)
    if head is None:
        sys.stdout.write("release: clean HEAD not proven; full suites run without release reuse\n")
        return None
    names = {dist.name for dist in metadata.distributions()}
    settings = {
        name: env.get(name)
        for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "COVERAGE_RCFILE", "COVERAGE_PROCESS_START")
    }
    identity = json.dumps(
        [
            sys.version,
            sys.executable,
            gate_units.identity_hash(Path(sys.executable).read_bytes()),
            settings,
            {name: metadata.version(name) for name in sorted(names)},
        ],
        sort_keys=True,
    )
    where = repo / ".blueprint-replay" / chain / gate_units.identity_hash(identity.encode())[:16]
    where.mkdir(parents=True, exist_ok=True)
    kept = release_coverage.ReleaseCoverage.open(where, head, floor)
    previous = where.parent / "last-attempt"
    identity = f"{where.name}/{head}"
    if not previous.is_file() or previous.read_text(encoding="utf-8") != identity:
        kept.retry.unlink(missing_ok=True)
    previous.write_text(identity, encoding="utf-8")
    sys.stdout.write(f"release: full-suite receipts {kept.receipts}; coverage belongs to {head}\n")
    return kept


def slow_receipts(repo: Path, receipts: Path | None) -> Path:
    return receipts.with_name(f"slow-{receipts.name}") if receipts is not None else shared_git_dir(repo) / "gate-receipts-slow.json"


def leaves_slow_out(repo: Path) -> bool:
    return "notslow" in gate_units.read_config(repo).marks.replace(" ", "")


def _is_path(repo: Path, word: str) -> bool:
    name = word.partition("::")[0]
    return "::" in word or "/" in name or name.endswith(".py") or (repo / name).exists()


def split_paths(repo: Path, args: str) -> tuple[list[str], str]:
    paths: list[str] = []
    options: list[str] = []
    value = False
    for word in shlex.split(args):
        if value or word.startswith("-") or not _is_path(repo, word):
            options.append(word)
            value = not value and word in _TAKES_A_VALUE
            continue
        name, separator, test = word.partition("::")
        if Path(name).is_absolute() and Path(name).is_relative_to(repo):
            name = Path(name).relative_to(repo).as_posix()
        paths.append(f"{posixpath.normpath(name)}{separator}{test}")
    return paths, shlex.join(options)


def _narrowed_to(repo: Path, config: gate_units.Config | None, args: str) -> tuple[list[str], str, list[str]]:
    paths, options = split_paths(repo, args)
    if not paths or config is None or not config.units:
        return paths, options, []
    declared = [posixpath.normpath(p) for unit in config.units for p in unit.paths]
    held: list[str] = []
    outside: list[str] = []
    for path in paths:
        inside = (
            [path] if any(gate_units.within(path, folder) for folder in declared) else [f for f in declared if gate_units.within(f, path)]
        )
        held += inside
        outside += [] if inside else [path]
    return held, options, outside


def commands(
    repo: Path,
    *,
    receipts: Path | None,
    lease_root: Path | None,
    pytest_args: str,
    whole: bool,
    cache: Path | None = None,
    unit_keys: dict[str, str] | None = None,
    only: str = "",
) -> tuple[list[str] | None, list[str]]:
    py = sys.executable
    config = None if is_workspace(repo) else gate_units.load(repo)
    plan = [py, "-m", "gate_runner_python", "plan", "--explain", "--plan", *(["--all"] if whole else [])] if is_workspace(repo) else None
    test = [py, "-m", "gate_runner", "test"]
    if receipts is not None:
        test += ["--receipts", str(receipts)]
    if lease_root is not None:
        test += ["--lease-root", str(lease_root)]
    if config is not None and config.coverage:
        where = cache or cache_dir(repo)
        runner = [py, "-m", "blueprint.unit_runner", "--repo", str(repo), "--cache", str(where), f"--pytest-args={pytest_args}"]
        given = [f"--keys={json.dumps(unit_keys, sort_keys=True)}"] if unit_keys is not None else []
        test += ["--", *runner, *given, *(["--whole"] if whole else []), *([f"--only={only}"] if only else [])]
    else:
        settings = gate_units.read_config(repo)
        base = settings.every_mark() if whole or only else settings.arguments()
        pytest_args = shlex.join([*base, *(["-m", only] if only else []), *shlex.split(pytest_args)])
        if whole:
            pytest_args = shlex.join([*shlex.split(pytest_args), "--maxfail=0"])
        workers = blueprint_tool(repo)[0].test.workers
        test += [
            "--",
            py,
            "-m",
            "gate_runner_python",
            "run",
            *(["--workers", str(workers)] if workers else []),
            *(["--release-pool"] if whole else []),
            f"--pytest-args={pytest_args}",
        ]
    return plan, test


def _execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
    if stdin is None:
        done = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, text=True, check=False)
        return done.returncode, done.stdout
    return subprocess.run(cmd, cwd=cwd, env=env, input=stdin, text=True, check=False).returncode, ""


def declared_floor(repo: Path) -> float | None:
    floor = config.tool(repo)[0].test.floor
    return floor if floor is not None else gate_py.coverage_fail_under(repo)


def _cov_off(repo: Path, extra: str) -> bool:
    words = [*gate_units.read_config(repo).pytest_args, *shlex.split(extra)]
    return any(a == "-pno:cov" or (a == "no:cov" and i > 0 and words[i - 1] == "-p") for i, a in enumerate(words))


def _environment(repo: Path, env: dict[str, str], *, whole: bool) -> dict[str, str]:
    child = {**env, **gate_units.read_config(repo).env}
    child.setdefault("GATE_TEST_BUDGET", "warn")
    if whole:
        child.update(GATE_BACKGROUND="1", GATE_TEST_BUDGET="strict")
    return child


def run(
    repo: Path,
    *,
    env: dict[str, str],
    receipts: Path | None,
    lease_root: Path | None,
    pytest_args: str | None = None,
    whole: bool,
    execute: Execute = _execute,
    cache: Path | None = None,
) -> int:
    member, env = gate_member.test_scope(repo, without_git_location(env), split_paths(repo, pytest_args or "")[0], whole=whole)
    config = None if is_workspace(repo) else gate_units.load(repo)
    measuring = config is not None and bool(config.coverage)
    filtered = bool(pytest_args and shlex.split(pytest_args))
    args, floor = gate_member.test_arguments(member, *_arguments(repo, pytest_args, whole=whole, measuring=measuring))
    chain = (
        _release_cache(repo, env["BLUEPRINT_RELEASE_CHAIN"], floor, env)
        if whole and not filtered and is_workspace(repo) and env.get("BLUEPRINT_RELEASE_CHAIN")
        else None
    )
    receipts = chain.receipts if chain is not None else receipts
    args = _failure_limit(args, env, enabled=not (whole or filtered or measuring))
    named, args, outside = _narrowed_to(repo, config, args) if filtered else ([], args, [])
    if config is not None and (problems := _problems(repo, config, outside)):
        sys.stderr.write("blueprint: " + "; ".join(problems) + "\n")
        return 2
    where = cache or cache_dir(repo)
    blank = filtered or (whole and chain is None)
    unit_keys = gate_units.keys(repo, config) if config is not None and (measuring or not blank) else None
    plan_cmd, test_cmd = commands(
        repo, receipts=receipts, lease_root=lease_root, pytest_args=args, cache=where, whole=whole, unit_keys=unit_keys
    )
    code, plan = _Execution(repo, env, execute).planned(
        _without_planner(repo, config, named, None if blank else where, unit_keys),
        None if plan_cmd is None else gate_member.planner(plan_cmd, member),
        blank=blank,
    )
    if code != 0:
        return code
    plan = gate_member.plan_for(plan, member)
    test_env = _environment(repo, env, whole=whole)
    if chain is not None:
        test_env["BLUEPRINT_RELEASE_RETRY"] = str(chain.retry)
    passes = [{"argv": test_cmd[3:], "plan": plan}]
    if not whole and not blank and leaves_slow_out(repo) and (slow_plan := _slow_plan(repo, config, plan, unit_keys)):
        slow = commands(
            repo,
            receipts=slow_receipts(repo, receipts),
            lease_root=lease_root,
            pytest_args=shlex.join(["--gate-runner-skip-long", unit_runner.failure_limit(env, whole=False)]),
            cache=where,
            whole=False,
            unit_keys=unit_keys,
            only="slow",
        )[1]
        passes.append({"argv": slow[3:], "plan": slow_plan})
    test_cmd, plan = ([sys.executable, "-m", "gate_runner", "test-series"], json.dumps(passes)) if len(passes) > 1 else (test_cmd, plan)
    code = _Execution(repo, test_env, execute).run(test_cmd, plan, floor, chain)
    judged = config is not None and measuring and not filtered and declared_floor(repo) is not None
    if code != 0 or not judged or config is None:
        return code
    return unit_runner.combine(repo, where, config, unit_keys)


@dataclass
class _Execution:
    repo: Path
    env: dict[str, str]
    execute: Execute

    def planned(self, fixed: str | None, cmd: list[str] | None, *, blank: bool) -> tuple[int, str]:
        if fixed is not None:
            return 0, fixed
        if cmd is None:
            return 0, whole_suite_plan()
        code, plan = self.execute(cmd, cwd=self.repo, stdin=None, env=self.env)
        if code != 0:
            return code, plan
        if blank:
            return code, "".join(f"{line.split(chr(9))[0]}\t\n" for line in plan.splitlines() if line)
        return code, gate_units.with_settings(plan, gate_units.read_config(self.repo))

    def run(self, test_cmd: list[str], plan: str, floor: float | None, chain: release_coverage.ReleaseCoverage | None) -> int:
        with scratch_root() as tmp:
            self.env.setdefault("PYTEST_DEBUG_TEMPROOT", tmp)
            if floor is not None:
                self.env["COVERAGE_FILE"] = str(chain.coverage if chain is not None else Path(tmp) / "data")
            code = self.execute(test_cmd, cwd=self.repo, stdin=plan, env=self.env)[0]
            complete = chain is None or chain.judge(plan)
            if code == 0 and floor is not None and complete:
                report = [*toolchain.for_stack("python").argv("coverage", self.repo), "report", "--show-missing", f"--fail-under={floor:g}"]
                code = self.execute(report, cwd=self.repo, stdin="", env=self.env)[0]
            elif code == 0 and floor is not None and chain is not None:
                previous = (chain.root / "full-pass.json").read_text(encoding="utf-8")
                sys.stdout.write(
                    f"release: coverage incomplete for {chain.commit}: suites reused from another commit; "
                    f"floor not judged; last full coverage pass {previous}\n"
                )
            if chain is not None:
                if release_coverage.clean_head(self.repo) != chain.commit:
                    chain.retry.unlink(missing_ok=True)
                    chain.receipts.write_text("{}", encoding="utf-8")
                    chain.coverage.unlink(missing_ok=True)
                    sys.stderr.write("release: HEAD or tree changed during tests; release evidence discarded\n")
                    return 1
                chain.finish(code if complete else 1)
        return code


def _without_planner(
    repo: Path, config: gate_units.Config | None, named: list[str], cache: Path | None, unit_keys: dict[str, str] | None
) -> str | None:
    if named:
        return "".join(f"{path}\t\n" for path in named)
    if config is None:
        return None
    if cache is None:
        return "".join(f"{path}\t\n" for unit in config.units for path in unit.paths)
    cached = unit_runner.cached(cache, config, unit_keys or {}) if config.coverage else None
    return gate_units.plan(repo, config, cached=cached, unit_keys=unit_keys)


def _failure_limit(args: str, env: dict[str, str], *, enabled: bool) -> str:
    return shlex.join([*shlex.split(args), unit_runner.failure_limit(env, whole=False)]) if enabled else args


def _slow_plan(repo: Path, config: gate_units.Config | None, plan: str, unit_keys: dict[str, str] | None) -> str:
    if config is not None:
        return gate_units.plan(repo, config, cached=None, unit_keys=unit_keys)
    return plan if any(line.split("\t")[1:2] not in ([], [""]) for line in plan.splitlines()) else ""


def _problems(repo: Path, config: gate_units.Config, outside: list[str]) -> list[str]:
    problems = list(config.problems)
    if outside:
        problems.append(f"no test unit holds {', '.join(outside)} (declared units list their paths)")
    if config.units and (uncovered := gate_units.uncovered_test_folders(repo, config)):
        problems.append(f"test folders outside declared units: {', '.join(uncovered)}")
    return problems


def _arguments(repo: Path, pytest_args: str | None, *, whole: bool, measuring: bool) -> tuple[str, float | None]:
    given = pytest_args or ""
    floor = declared_floor(repo) if whole and not measuring and not shlex.split(given) else None
    if floor is not None and _cov_off(repo, given):
        message = f'floor {floor:g} not judged: pytest-args turn the cov plugin off; set coverage = "coverage" to measure it'
        sys.stderr.write(f"blueprint: {message}\n")
        floor = None
    own: list[str] = []
    if not whole and not shlex.split(given):
        own += ["--gate-runner-skip-long"]
    if whole and config.tool(repo)[0].test.randomize:
        own += ["-p", "randomly"]
    if floor is not None:
        own += ["--cov", "--cov-append", "--cov-report=", "--cov-fail-under=0"]
    default = "" if measuring or floor is not None else DEFAULT_PYTEST_ARGS
    return shlex.join([*own, *shlex.split(pytest_args if pytest_args is not None else default)]), floor
