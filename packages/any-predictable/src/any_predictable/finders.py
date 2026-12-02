"""The seven finders: each takes one public module-level function and says why it calls for a property test, or nothing.

A finder is a small function `(fn, ctx) -> reason | None`; its code (`P1`..`P7`), the words for what matched and the hint
for the AI live next to it in `CODES`. A function with I/O, `await`, time, sleeping or randomness is never a candidate:
it gets example tests, not properties.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    Fn = ast.FunctionDef

_IMPURE_CALLS = {"open", "print", "input", "exec", "eval", "sleep"}
_IMPURE_ROOTS = {
    "os", "subprocess", "shutil", "socket", "requests", "httpx", "urllib", "random", "time", "datetime", "logging", "sys",
    "asyncio", "sqlite3", "threading", "secrets", "uuid",
}  # fmt: skip
_IMPURE_METHODS = {
    "read_text", "write_text", "read_bytes", "write_bytes", "open", "mkdir", "unlink", "exists", "is_file", "is_dir", "iterdir",
    "glob", "rglob", "stat", "now", "today", "send", "recv", "execute", "commit", "sleep",
}  # fmt: skip
_PAIRS = (("parse", "format"), ("encode", "decode"), ("dumps", "loads"), ("serialize", "deserialize"), ("pack", "unpack"),
          ("escape", "unescape"), ("to_", "from_"))  # fmt: skip
_IDEMPOTENT = re.compile(r"normali[sz]e|canonical|slug|sanitize|dedupe|dedup|strip|clean|trim|squash|collapse|fold", re.IGNORECASE)
_PARSER = re.compile(r"parse|split|extract|tokeni[sz]e|decode|read_\w+|scan|match|detect|find_", re.IGNORECASE)
_COLLECTION = re.compile(r"merge|sort|group|chunk|paginate|dedupe|window|partition|batch|rank|order|slice", re.IGNORECASE)
_SEQUENCE = re.compile(r"list|Sequence|Iterable|tuple|set")
_BRANCHES = ast.If | ast.Match | ast.IfExp | ast.For | ast.While | ast.Try


@dataclass(frozen=True)
class Context:
    """What a finder knows beyond the function: the module's function names, the helpers it reaches, and whether any is impure."""

    names: tuple[str, ...]
    loops: frozenset[str]  # functions of the module that hold a `while`, reached from this one (itself included)
    impure: bool


@dataclass(frozen=True)
class Spec:
    """One rule: `title` says what matched, `hint` is what the AI should do about it, `find` decides."""

    title: str
    hint: str
    find: Callable[[ast.FunctionDef, Context], str | None]


def _annotation(arg: ast.arg) -> str:
    return ast.unparse(arg.annotation) if arg.annotation else ""


def _kind(arg: ast.arg) -> str:
    return _annotation(arg).split("|")[0].strip()


def _params(fn: ast.FunctionDef) -> list[ast.arg]:
    return [a for a in fn.args.args + fn.args.kwonlyargs if a.arg not in {"self", "cls"}]


def _returns(fn: ast.FunctionDef) -> str:
    return ast.unparse(fn.returns) if fn.returns else ""


def is_impure(fn: ast.AST) -> bool:
    """Whether `fn` awaits, reads or writes outside itself, or reads the clock or a random source."""
    for node in ast.walk(fn):
        if isinstance(node, ast.Await | ast.AsyncFor | ast.AsyncWith):
            return True
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in _IMPURE_CALLS:
            return True
        if isinstance(func, ast.Attribute):
            root: ast.expr = func
            while isinstance(root, ast.Attribute):
                root = root.value
            if (isinstance(root, ast.Name) and root.id in _IMPURE_ROOTS) or func.attr in _IMPURE_METHODS:
                return True
    return False


def _branches(fn: ast.FunctionDef) -> int:
    return sum(isinstance(node, _BRANCHES) for node in ast.walk(fn))


def _loop(_fn: ast.FunctionDef, ctx: Context) -> str | None:
    if ctx.loops and not ctx.impure:
        return f"reaches a while loop ({', '.join(sorted(ctx.loops))})"
    return None


def _related_numbers(fn: ast.FunctionDef, ctx: Context) -> str | None:
    numbers = {a.arg for a in _params(fn) if _kind(a) in {"int", "float"}}
    related: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
            operands = [node.left, node.right]
        elif isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
        else:
            continue
        used = {x.id for operand in operands for x in ast.walk(operand) if isinstance(x, ast.Name) and x.id in numbers}
        if len(used) >= 2:
            related |= used
    if related and not ctx.impure:
        return f"numeric parameters {', '.join(sorted(related))} are subtracted or compared"
    return None


def _round_trip(fn: ast.FunctionDef, ctx: Context) -> str | None:
    for one, other in _PAIRS:
        partner = fn.name.replace(one, other, 1)
        if one in fn.name and partner != fn.name and partner in ctx.names and not ctx.impure:
            return f"has the round-trip partner {partner}"
    return None


def _normaliser(fn: ast.FunctionDef, ctx: Context) -> str | None:
    takes_text = any(_kind(a) in {"str", "bytes"} for a in _params(fn))
    if _IDEMPOTENT.search(fn.name) and _returns(fn) == "str" and takes_text and not ctx.impure:
        return "is a str -> str normaliser"
    return None


def _parser(fn: ast.FunctionDef, ctx: Context) -> str | None:
    takes_text = any(_kind(a) in {"str", "bytes"} for a in _params(fn))
    returns = _returns(fn)
    count = _branches(fn)
    if _PARSER.search(fn.name) and takes_text and returns not in {"", "None", "str", "bool"} and count >= 3 and not ctx.impure:
        return f"is parser-like ({count} branches, returns {returns[:30]})"
    return None


def _collection(fn: ast.FunctionDef, ctx: Context) -> str | None:
    takes_collection = any(_SEQUENCE.search(_annotation(a)) for a in _params(fn))
    if _COLLECTION.search(fn.name) and takes_collection and _SEQUENCE.search(_returns(fn)) and not ctx.impure:
        return "is a collection transform"
    return None


def _division(fn: ast.FunctionDef, ctx: Context) -> str | None:
    divides = any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div | ast.FloorDiv | ast.Mod) for n in ast.walk(fn))
    if _returns(fn) in {"int", "float"} and divides and not ctx.impure:
        return "divides or takes a remainder in a numeric result"
    return None


_TIMEOUT = (
    "Give the test a HARD kill timeout of a few hundredths of a second (a thread or subprocess you terminate; a Hypothesis "
    "`deadline` cannot interrupt a loop that never ends, and memory grew to 4.7 GB before an alarm fired when one did not "
    "return), and use `@settings(derandomize=True, max_examples=...)`."
)

CODES: dict[str, Spec] = {
    "P1": Spec(
        "reaches a while loop",
        "Property to try: the call returns for every input, at the edges (0, 1, -1, huge, equal values) and not only the "
        "happy ones, and its result obeys the loop's own invariant (covers the input, shrinks, stays in range). " + _TIMEOUT,
        _loop,
    ),
    "P2": Spec(
        "two numeric parameters are subtracted or compared",
        "Property to try: the result under swapped arguments, equal arguments and boundary values (0, -1, max): "
        "assert the relation the name promises (ordered, non-negative, symmetric or antisymmetric), never a re-computed formula.",
        _related_numbers,
    ),
    "P3": Spec(
        "has a round-trip partner",
        "Property to try: decode(encode(x)) == x for every x the encoder accepts, and the decoder never raises anything but "
        "its documented error on arbitrary input (strategies: text(), binary(), nested lists and dicts).",
        _round_trip,
    ),
    "P4": Spec(
        "is a str -> str normaliser",
        "Property to try: idempotent, f(f(x)) == f(x), for arbitrary text (include whitespace, unicode, empty), and the "
        "output keeps the invariant the name promises (no leading space, lower case, ...).",
        _normaliser,
    ),
    "P5": Spec(
        "is parser-like",
        "Property to try: arbitrary text (st.text(), st.binary()) either parses or raises only the documented error, never "
        "another exception; and what it returns, formatted again, parses to the same value.",
        _parser,
    ),
    "P6": Spec(
        "is a collection transform",
        "Property to try: collection laws over st.lists: length, order, permutation (same multiset), idempotence of sort or "
        "merge, and the empty and single-item cases.",
        _collection,
    ),
    "P7": Spec(
        "divides or takes a remainder in a numeric result",
        "Property to try: a zero divisor is refused the documented way, the result stays in range at the boundaries "
        "(0, 1, -1, max), and q * d + r == n holds where the function is a division.",
        _division,
    ),
}


def context(fn: ast.FunctionDef, functions: dict[str, ast.FunctionDef]) -> Context:
    """The function's reach through the module's own functions: the loops it hits and whether any step is impure."""
    seen: set[str] = set()
    pending = [fn.name]
    while pending:
        name = pending.pop()
        if name in seen or name not in functions:
            continue
        seen.add(name)
        pending.extend(c.func.id for c in ast.walk(functions[name]) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name))
    loops = frozenset(n for n in seen if any(isinstance(x, ast.While) for x in ast.walk(functions[n])))
    return Context(tuple(functions), loops, any(is_impure(functions[n]) for n in seen))


def _stub(fn: ast.FunctionDef) -> bool:
    """A body of only a docstring, `...` or `pass`: an overload or a protocol method, nothing to test."""
    return all(isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) for s in fn.body)


def candidates(tree: ast.Module) -> list[ast.FunctionDef]:
    """The public module-level synchronous functions of a file."""
    return [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and not node.name.startswith("_")
        and not _stub(node)
        and not any(ast.unparse(d).split(".")[-1] == "overload" for d in node.decorator_list)
    ]


def hits(tree: ast.Module, codes: tuple[str, ...]) -> list[tuple[ast.FunctionDef, str]]:
    """Each (function, code) the finders of `codes` report in `tree`."""
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    found: list[tuple[ast.FunctionDef, str]] = []
    for fn in candidates(tree):
        ctx = context(fn, functions)
        found.extend((fn, code) for code in codes if CODES[code].find(fn, ctx) is not None)
    return found
