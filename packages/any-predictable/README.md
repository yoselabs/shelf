# any-predictable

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

**Default view:** `check_exhaustive(root, rows, kinds, debt_until)`: the gate, with one hint per unlisted finding; `scan(root)` is the same findings as data.

**Opt-ins:** the rows (path, function and set, with a reason and a date), `kinds` for their reason prefixes, `debt_until`, and `scope` for the globs read.

`scan(root)` returns every `Finding` (form, file, line, function, set, members, hint); `exhaustive_rule(root, rows, kinds, debt_until)` is
the any-arch `Rule`; `check_exhaustive` is `check` plus one hint per unlisted finding. Consumers own their rows, in their own
`tests/test_arch_*.py`. Depends on `any-arch` only.
