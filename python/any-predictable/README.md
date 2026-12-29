# any-predictable

**Find the Python a type checker cannot make predictable, as [any-arch](../any-arch/README.md) rules, and tell an AI what to do about each
hit.** Two rules live here: a public function that calls for a Hypothesis property test has none (`rule`), and a branch on a closed set
(Enum, `Literal`, tagged union) silently ignores a member the type checker does not force it to handle (`exhaustive_rule`). Each reports with a hint; the consumer owns its rows.

Default view: `rule(root, rows)` for the property-test rule, `check_exhaustive(root, rows, kinds, debt_until)` for the exhaustive-branch rule; each is the gate with one hint per unlisted finding.
Opt-ins: `codes=` narrows the property finders; `kinds=`, `debt_until=` and `scope=` pass through to the `Rule` in both; `scan(root)` is the exhaustive findings as data.

## Hypothesis needed

**Stop hand-picking which functions deserve a property test.** Seven AST finders name the public functions that call for a Hypothesis
test (a loop, two related numbers, a round-trip pair, a normaliser, a parser, a collection transform, a division), a check says whether
the package's tests already test the function with Hypothesis, and the failure text tells an AI which property to write. It is a pack
for [any-arch](../any-arch/README.md): the engine and the rows stay there and in the consumer's own `python/tests/test_arch_*.py`.

```python
from datetime import date
from any_arch import check, rows
from any_predictable import rule

UNTESTED = rule(ROOT, rows("debt: write the property test", "python/a/src/a/m.py:shrink#P1"), debt_until=date(2026, 12, 27))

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

A function with I/O, `await`, time, sleeping or randomness is never a candidate. "Tested" means a test in the same package's `python/tests/`
decorated with Hypothesis's `given` that names the function; `given` is resolved through the imports (`from hypothesis import given
[as g]`, `import hypothesis [as h]`), so pytest-bdd's `given` does not count. Not here: the engine (any-arch), a package's rows.

## Exhaustive branches

**Catch the branch that silently ignores the member you just added.** A new member lands in an Enum, a `Literal` alias or a tagged union of
dataclasses, and some `if` chain, dispatch table or subset set keeps working as if it were not there. pyrefly (strict) reports 0 errors for
most of those sites. `any-predictable` finds them with the AST, as [any-arch](../any-arch/README.md) rules, and tells an AI what to do about
each one.

```python
from any_predictable import check_exhaustive, exhaustive_rule

def test_branches_are_exhaustive():
    check_exhaustive(ROOT, ROWS, ("debt", "outcome"), DEBT_UNTIL)     # ROWS: any-arch rows, keyed `path:function:Set`
```

A failure prints the finding's hint, for example: *this branch tests every member of Verdict (members: PASS, FAIL, STALE) and ends in a
raise. Make it total: use match with case _: assert_never(v), or end the chain with else: assert_never(v), so adding a member becomes a type
error here. If the default is deliberate, say why in an exemption with a reason and a date.*

| form (finder) | a hit is | clean when |
|---|---|---|
| `membership` | a tuple, set or list literal naming 2+ members of one set (after `in`, assigned, passed, an operand of `&`) | the fact is a property of the member, or the list is pinned by a test |
| `chain` | an if/elif chain, a run of sibling ifs, or a `match`, that tests every member (2+) and ends in nothing or in `raise`, where the return type does not force it | it ends in `assert_never`, or the function returns a value from every arm |
| `table` | a dict literal keyed by 2+ members | a test pins its keys to the members |
| `value` | `x.value == "s"` where `"s"` is a member's string | the member is compared |

Out of scope, by measurement: a default `else` / `case _` (about 40% are deliberate folds), a chain that tests only some members (an
intentional subset), a ternary chain. pyrefly already reports the chains the return type forces and the ones that end in `assert_never`;
the rule does not repeat them. Measured 2026-12-02: the shelf's 21 hits, 18 of them a site to revisit when a member is added, 3 an ordered
list on purpose; a2kay's 9 hits, 6 real, 3 an intentional `{"=", "!="}` subset. Scan time on the shelf: about 2 s.

Resolution is static and by name: Enum classes, module-level `X = Literal[...]` aliases (a subject is typed by its parameter's annotation),
module-level unions of dataclasses. A name defined in several packages resolves to the one in the file's own package. Blind spots: a set
that flows through a plain `str`, a subject typed by `self.attr` or a call result, a branch split across functions, an import alias, ternary
chains.


`scan(root)` returns every `Finding` (form, file, line, function, set, members, hint); `exhaustive_rule(root, rows, kinds, debt_until)` is
the any-arch `Rule`; `check_exhaustive` is `check` plus one hint per unlisted finding. Consumers own their rows, in their own
`python/tests/test_arch_*.py`. Depends on `any-arch` only.
