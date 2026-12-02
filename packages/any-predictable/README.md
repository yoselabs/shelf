# any-predictable

**Stop hand-picking which functions deserve a property test.** Seven AST finders name the public functions that call for a Hypothesis
test (a loop, two related numbers, a round-trip pair, a normaliser, a parser, a collection transform, a division), a check says whether
the package's tests already test the function with Hypothesis, and the failure text tells an AI which property to write. It is a pack
for [any-arch](../any-arch/README.md): the engine and the rows stay there and in the consumer's own `tests/test_arch_*.py`.

Default view: `rule(root, rows)` returns an any-arch `Rule` over `packages/*/src/**/*.py`; each hit is keyed `path:function#CODE` and its failure text carries the hint of every code.
Opt-ins: `codes=` narrows the finders, `kinds=`, `debt_until=` and `scope=` pass through to the `Rule`.

```python
from datetime import date
from any_arch import check, rows
from any_predictable import rule

UNTESTED = rule(ROOT, rows("debt: write the property test", "packages/a/src/a/m.py:shrink#P1"), debt_until=date(2026, 12, 27))

def test_every_function_that_needs_a_property_has_one():
    check(UNTESTED, ROOT)
```

| code | the function | property the hint names |
|---|---|---|
| P1 | reaches a `while` loop | it returns at the edges, under a hard kill timeout of a few hundredths of a second, `derandomize=True` |
| P2 | subtracts or compares two numeric parameters | the relation under swapped, equal and boundary values |
| P3 | has a round-trip partner (`encode`/`decode`, `parse`/`format`, `to_x`/`from_x`) | `decode(encode(x)) == x` |
| P4 | is a `str -> str` normaliser | `f(f(x)) == f(x)` |
| P5 | is parser-like (text in, a structure out, 3+ branches) | only the documented error on any text |
| P6 | is a collection transform (merge, sort, group, chunk, window) | length, order, permutation |
| P7 | divides or takes a remainder in a numeric result | zero divisor, range at the boundaries |

A function with I/O, `await`, time, sleeping or randomness is never a candidate. "Tested" means a test in the same package's `tests/`
decorated with Hypothesis's `given` that names the function; `given` is resolved through the imports (`from hypothesis import given
[as g]`, `import hypothesis [as h]`), so pytest-bdd's `given` does not count. Not here: the engine (any-arch), a package's rows.
