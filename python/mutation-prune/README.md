# mutation-prune

Stop guessing which unit tests are redundant. Mutate one domain's modules with mutmut, run each mutant against only
the tests whose coverage reaches its lines, and get the tests a mutation run proves can go. Results are cached per
mutant, so a repeat re-runs only what changed. Only a pytest exit code of 1 counts as a kill; a hang or a collection
error never does.

```bash
uv run --with 'mutation-prune[mutmut]' mutation-prune --source src/mypkg --domains prune.toml --domain orders
```

```python
from pathlib import Path
from mutation_prune import PruneConfig, load_domains, prune

cfg = PruneConfig(root=Path("."), source="src/mypkg", domains=load_domains(Path("prune.toml")), cache_name="mypkg")
prune(cfg, "orders")            # report.md and report.json land in .prune/orders/
```

| parameter | job |
|---|---|
| `root`, `source` | the checkout and the package folder under it; the package coverage measures is `source`'s last part |
| `domains` | `skip`, `exclude_marks`, `scenarios` (test path prefixes that are scenarios, kept apart from unit tests) and `[domains.<name>] modules` (globs under `source`) |
| `tests_dir`, `also_copy` | the tests folder; files mutmut copies into the mutants tree |
| `cache_name`, `state_dir`, `out_dir`, `tmp_root` | where state, reports and per-mutant temp folders go; state is one folder per checkout |
| `coverage_config` | a coverage TOML for the contexts run; the default keeps `patch = ["subprocess"]` off so child processes carry their test's context |

The project's own test run needs `pytest-cov` and `pytest-xdist`. Nothing here edits a test.
